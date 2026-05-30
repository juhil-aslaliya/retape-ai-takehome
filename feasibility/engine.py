from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from collections import defaultdict

from feasibility.models import Client, CreditorRules, Offer, default_first_payment_date, monthly_payment_dates

@dataclass
class ScheduleRow:
    date: date
    creditor_payment_cents: int
    program_fee_cents: int
    bank_fee_cents: int
    balance_cents: int

@dataclass
class FundsOption:
    amount_cents: int
    within_guardrail: bool
    reason: str
    date: date | None = None
    num_drafts: int | None = None

@dataclass
class AdditionalFunds:
    lump_sum: FundsOption
    monthly_increment: FundsOption

@dataclass
class Result:
    feasible: bool
    pay_shape_used: str | None = None
    schedule: list[ScheduleRow] | None = None
    additional_funds: AdditionalFunds | None = None

    def to_dict(self) -> dict:
        out: dict = {"feasible": self.feasible, "pay_shape_used": self.pay_shape_used}
        out["schedule"] = (
            [
                {
                    "date": r.date.isoformat(),
                    "creditor_payment_cents": r.creditor_payment_cents,
                    "program_fee_cents": r.program_fee_cents,
                    "bank_fee_cents": r.bank_fee_cents,
                    "balance_cents": r.balance_cents,
                }
                for r in self.schedule
            ]
            if self.schedule is not None
            else None
        )
        if self.additional_funds is None:
            out["additional_funds"] = None
        else:
            def opt(o: FundsOption) -> dict:
                d = {
                    "amount_cents": o.amount_cents,
                    "within_guardrail": o.within_guardrail,
                    "reason": o.reason,
                }
                if o.date is not None:
                    d["date"] = o.date.isoformat()
                if o.num_drafts is not None:
                    d["num_drafts"] = o.num_drafts
                return d

            out["additional_funds"] = {
                "lump_sum": opt(self.additional_funds.lump_sum),
                "monthly_increment": opt(self.additional_funds.monthly_increment),
            }
        return out

def round_half_up(n: float) -> int:
    return math.floor(n + 0.5)

def calculate_floors(k: int, rules: CreditorRules) -> list[int]:
    F = []
    tiers = sorted(rules.min_payment_tiers)
    for i in range(k):
        pos = i + 1
        tier_min = 0
        for from_p, min_cents in tiers:
            if pos >= from_p:
                tier_min = max(tier_min, min_cents)
        token_min = rules.min_payment_cents
        if pos > rules.max_token_pays:
            token_min = rules.min_payment_cents + 1
        F.append(max(rules.min_payment_cents, tier_min, token_min))
    return F

def get_even_sequence(k: int, T: int, F: list[int]) -> list[int] | None:
    base = T // k
    rem = T % k
    seq = [base] * (k - rem) + [base + 1] * rem
    for i in range(k):
        if seq[i] < F[i]:
            return None
    return seq

def get_balloon_sequence(k: int, T: int, F: list[int]) -> list[int] | None:
    seq = []
    prev = 0
    for i in range(k):
        val = max(F[i], prev)
        seq.append(val)
        prev = val
    if sum(seq) > T:
        return None
    seq[-1] += T - sum(seq)
    return seq

def get_staircase_sequence(k: int, T: int, F: list[int], S: int) -> list[int] | None:
    def generate_partitions(n: int, parts: int):
        if parts == 1:
            yield [n]
            return
        for i in range(1, n - parts + 2):
            for rest in generate_partitions(n - i, parts - 1):
                yield [i] + rest

    best_seq = None
    for s in range(1, S + 1):
        for partition in generate_partitions(k, s):
            g = partition[0]
            for p in partition[1:]:
                g = math.gcd(g, p)
            if T % g != 0:
                continue

            F_prime = []
            idx = 0
            for L in partition:
                max_f = 0
                for i in range(idx, idx + L):
                    max_f = max(max_f, F[i])
                F_prime.append(max_f)
                idx += L

            for i in range(1, s):
                F_prime[i] = max(F_prime[i], F_prime[i-1] + 1)

            def search(seg_idx: int, current_sum: int, prev_v: int):
                if seg_idx == s - 1:
                    rem = T - current_sum
                    if rem % partition[seg_idx] == 0:
                        v_s = rem // partition[seg_idx]
                        if v_s >= F_prime[seg_idx] and v_s > prev_v:
                            yield [v_s]
                    return
                L = partition[seg_idx]
                min_v = max(F_prime[seg_idx], prev_v + 1)
                min_rest = sum(partition[i] * max(F_prime[i], min_v + (i - seg_idx)) for i in range(seg_idx + 1, s))
                max_v = (T - current_sum - min_rest) // L
                
                for v in range(min_v, max_v + 1):
                    for tail in search(seg_idx + 1, current_sum + L * v, v):
                        yield [v] + tail
                        return

            for vals in search(0, 0, -1):
                seq = []
                for L, v in zip(partition, vals):
                    seq.extend([v] * L)
                if best_seq is None or seq < best_seq:
                    best_seq = seq

    return best_seq

def find_schedule_sequence(k: int, T: int, rules: CreditorRules) -> tuple[list[int] | None, str]:
    F = calculate_floors(k, rules)
    if rules.even_pays:
        return get_even_sequence(k, T, F), "even"
    elif rules.is_ballooning_allowed:
        return get_balloon_sequence(k, T, F), "balloon"
    else:
        return get_staircase_sequence(k, T, F, rules.max_segments), "staircase"

def simulate_ledger_with_injections(k: int, seq: list[int], rules: CreditorRules, client: Client, cadence_dates: list[date], program_fee_cents: int, lump_sum: int, draft_increment: int) -> tuple[list[int] | None, dict[date, int] | None]:
    events = defaultdict(int)
    for entry in client.ledger:
        if entry.date > client.as_of_date:
            if entry.type == "credit":
                events[entry.date] += entry.amount_cents + draft_increment
            else:
                events[entry.date] -= entry.amount_cents
    
    if lump_sum > 0:
        events[client.as_of_date + timedelta(days=1)] += lump_sum

    for i in range(k):
        d = cadence_dates[i]
        events[d] -= seq[i]
        events[d] -= rules.bank_fee_cents

    all_dates = sorted(set(list(events.keys()) + cadence_dates))
    
    balances = {}
    cb = client.current_balance_cents
    for d in all_dates:
        cb += events[d]
        balances[d] = cb

    if any(b < 0 for b in balances.values()):
        return None, None

    fee_schedule = []
    rem_fee = program_fee_cents
    for d_fee in cadence_dates:
        if rem_fee == 0:
            fee_schedule.append(0)
            continue
        mb = min(balances[d] for d in all_dates if d >= d_fee)
        c = min(rem_fee, mb)
        fee_schedule.append(c)
        rem_fee -= c
        for d in all_dates:
            if d >= d_fee:
                balances[d] -= c

    if rem_fee > 0:
        return None, None
        
    return fee_schedule, balances

def calc_required_lump_sum(k: int, seq: list[int], rules: CreditorRules, client: Client, cadence_dates: list[date], program_fee_cents: int) -> int:
    events = defaultdict(int)
    for entry in client.ledger:
        if entry.date > client.as_of_date:
            if entry.type == "credit":
                events[entry.date] += entry.amount_cents
            else:
                events[entry.date] -= entry.amount_cents
    for i in range(k):
        d = cadence_dates[i]
        events[d] -= seq[i]
        events[d] -= rules.bank_fee_cents
    
    all_dates = sorted(set(list(events.keys()) + cadence_dates))
    balances = {}
    cb = client.current_balance_cents
    for d in all_dates:
        cb += events[d]
        balances[d] = cb
        
    min_b = min(balances.values()) if balances else cb
    L1 = max(0, -min_b)
    
    cb_L1 = client.current_balance_cents + L1
    balances_L1 = {}
    for d in all_dates:
        cb_L1 += events[d]
        balances_L1[d] = cb_L1
        
    rem_fee = program_fee_cents
    for d_fee in cadence_dates:
        if rem_fee == 0: break
        mb = min(balances_L1[d] for d in all_dates if d >= d_fee)
        c = min(rem_fee, mb)
        rem_fee -= c
        for d in all_dates:
            if d >= d_fee: balances_L1[d] -= c
            
    return L1 + rem_fee

def evaluate_offer(client: Client, offer: Offer, rules: CreditorRules) -> Result:
    offer_total = round_half_up(offer.settlement_pct * offer.current_balance_cents)
    program_fee = round_half_up(rules.program_fee_pct * offer.original_balance_cents)

    horizon = client.last_draft_date
    start_date = offer.first_payment_date or default_first_payment_date(client)
    
    cadence_dates = []
    count = 0
    while True:
        d = monthly_payment_dates(start_date, count + 1)[-1]
        if d > horizon:
            break
        cadence_dates.append(d)
        count += 1

    max_k = min(rules.max_payments, rules.max_terms)
    
    best_feasible_k = None
    best_feasible_seq = None
    best_feasible_fee = None
    best_feasible_shape = None
    best_feasible_balances = None
    best_score = None

    min_lump_sum = float('inf')
    min_monthly_increment = float('inf')
    
    draft_dates = [e.date for e in client.ledger if e.type == "credit" and e.date > client.as_of_date]
    num_future_drafts = len(draft_dates)
    guardrail_X = max(10000, round_half_up(0.40 * client.draft_amount_cents))

    for k in range(1, max_k + 1):
        if k > len(cadence_dates):
            break
            
        seq, shape = find_schedule_sequence(k, offer_total, rules)
        if not seq:
            continue
            
        fee_schedule, balances = simulate_ledger_with_injections(k, seq, rules, client, cadence_dates, program_fee, 0, 0)
        
        if fee_schedule is not None:
            seq_padded = seq + [0] * (len(cadence_dates) - k)
            score = (fee_schedule, [-x for x in seq_padded])
            if best_score is None or score > best_score:
                best_score = score
                best_feasible_k = k
                best_feasible_seq = seq
                best_feasible_fee = fee_schedule
                best_feasible_shape = shape
                best_feasible_balances = balances
                
        L = calc_required_lump_sum(k, seq, rules, client, cadence_dates, program_fee)
        if L < min_lump_sum:
            min_lump_sum = L
            
        if num_future_drafts > 0:
            low, high = 0, offer_total * 2
            ans = float('inf')
            while low <= high:
                mid = (low + high) // 2
                f, _ = simulate_ledger_with_injections(k, seq, rules, client, cadence_dates, program_fee, 0, mid)
                if f is not None:
                    ans = mid
                    high = mid - 1
                else:
                    low = mid + 1
            if ans < min_monthly_increment:
                min_monthly_increment = ans

    if best_feasible_k is not None:
        schedule = []
        for i, d in enumerate(cadence_dates):
            cp = best_feasible_seq[i] if i < best_feasible_k else 0
            bf = rules.bank_fee_cents if i < best_feasible_k else 0
            pf = best_feasible_fee[i]
            if cp > 0 or pf > 0 or bf > 0:
                schedule.append(ScheduleRow(
                    date=d,
                    creditor_payment_cents=cp,
                    program_fee_cents=pf,
                    bank_fee_cents=bf,
                    balance_cents=best_feasible_balances[d]
                ))
                
        return Result(
            feasible=True,
            pay_shape_used=best_feasible_shape,
            schedule=schedule,
            additional_funds=None
        )

    if min_lump_sum == float('inf'):
        return Result(feasible=False, additional_funds=AdditionalFunds(
            lump_sum=FundsOption(amount_cents=0, within_guardrail=False, reason="No valid payment sequences exist."),
            monthly_increment=FundsOption(amount_cents=0, within_guardrail=False, reason="No valid payment sequences exist.")
        ))

    guardrail_L = round_half_up(0.65 * offer_total)
    
    lump_reason = "" if min_lump_sum <= guardrail_L else f"Lump sum {min_lump_sum} exceeds guardrail {guardrail_L}."
    lump_opt = FundsOption(
        amount_cents=min_lump_sum,
        within_guardrail=min_lump_sum <= guardrail_L,
        reason=lump_reason,
        date=client.as_of_date + timedelta(days=1)
    )

    if num_future_drafts == 0:
        inc_opt = FundsOption(
            amount_cents=0, within_guardrail=False, reason="No future drafts available to increment.", num_drafts=0
        )
    elif min_monthly_increment == float('inf'):
        inc_opt = FundsOption(
            amount_cents=0, within_guardrail=False, reason="Cannot be solved with monthly increments.", num_drafts=num_future_drafts
        )
    else:
        inc_reason = "" if min_monthly_increment <= guardrail_X else f"Monthly increment {min_monthly_increment} exceeds guardrail {guardrail_X}."
        inc_opt = FundsOption(
            amount_cents=min_monthly_increment,
            within_guardrail=min_monthly_increment <= guardrail_X,
            reason=inc_reason,
            num_drafts=num_future_drafts
        )

    return Result(
        feasible=False,
        additional_funds=AdditionalFunds(lump_sum=lump_opt, monthly_increment=inc_opt)
    )
