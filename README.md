# Settlement Feasibility & Fee Engine — Take-home

Welcome, and thanks for taking the time. The full problem is in
[`ASSIGNMENT.md`](./ASSIGNMENT.md). This README is just orientation.

## The task in one line

Given a client's escrow account, a settlement offer, and a creditor's rules,
decide whether the offer is affordable (and schedule it, collecting our fee as
early as allowed) or — if not — compute the minimum extra funding needed.

## Setup

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
```

## Layout

```
hiring_takehome/
├── ASSIGNMENT.md            # full specification — read this
├── feasibility/
│   ├── models.py            # data models, JSON loaders, date/EOM helpers (provided)
│   └── engine.py            # >>> implement evaluate_offer here <<< (+ Result shape)
├── cases/                   # four example cases (client.json / offer.json / creditor_rules.json)
│   ├── case1_feasible_even
│   ├── case2_infeasible_minima
│   ├── case3_balloon
│   └── case4_tiers
├── tests/
│   ├── test_smoke.py        # scaffolding sanity tests (pass out of the box)
│   └── test_cases.py        # example expectations — make these pass, then add your own
├── run.py                   # python run.py cases/<case>
└── requirements.txt
```

## Run

```bash
# evaluate a single case (prints the Result as JSON)
python run.py cases/case1_feasible_even

# tests
pytest -q
```

Out of the box, `tests/test_smoke.py` passes and `tests/test_cases.py` fails —
the latter is your target. Go beyond those four cases with your own tests.

## What to submit

Your implementation, your tests, and a short README section describing:
- your approach and the alternatives you considered,
- **your interpretation of the payment shapes** (even / staircase / balloon — we
  left these loosely defined on purpose),
- assumptions you made, and known edge cases / limitations.

Budget ~5–6 hours. Prefer a correct, well-tested core over breadth. When in
doubt, write down your assumption and keep going.

## Implementation Notes

### Approach & Alternatives Considered
To maximize early program fee collection, the overarching strategy is to **minimize early creditor payments**. By keeping creditor payments as low as possible early on, we maximize the "free cash" available in the escrow account, allowing the program fee to be fully extracted as quickly as possible.
1. **Core algorithm:** For each valid payment length `k`, I calculate the lexicographically smallest payment sequence (i.e., delaying large payments to the end) that perfectly satisfies the minimums, exact sum, and segment requirements.
2. **Simulation:** I chronologically simulate the ledger to determine if the minimum account balance remains `>= 0`. The maximum safe fee that can be taken on any date is exactly the minimum future balance from that point onward. We evaluate all possible `k` and pick the one that gives the lexicographically largest front-loaded fee schedule.
3. **Infeasible cases:** If no schedule works, I calculate the `lump_sum` analytically (by finding the exact deficit after front-loading the remaining fee on a simulated `L`-injected balance). For `monthly_increment`, I binary search over possible values up to a ceiling, which guarantees finding the exact minimum efficiently.

*Alternatives:* I considered formulating the shape generation as a generic Integer Linear Program (ILP), but since `k` is relatively small in standard cases, generating partitions and using recursive GCD-pruned search easily executes in sub-millisecond time while guaranteeing the exact algebraic minimums.

### Interpretation of Payment Shapes
The shape dictates how "late" we can push the bulk of the settlement:
- **Even:** Exact flat distribution. Remainder cents are tacked onto the very final payments to preserve the non-decreasing rule.
- **Balloon:** The ultimate delay. We pay the absolute minimum permitted by tiers and the token-pay limits for the first `k-1` payments. The entire remaining balance of the settlement is dumped onto the final payment. This shape naturally produces a massive spike.
- **Staircase:** The schedule is bounded to at most `max_segments` distinct payment levels. To find the optimal shape, I partition the `k` payments into up to `max_segments` lengths. For each partition, I find the smallest possible strictly-increasing payment values (`v_1 < v_2 < ... < v_s`) that respect their respective segment floors and sum precisely to the settlement total.

### Assumptions & Known Edge Cases
- **Rounding:** Implemented strict round-half-up (away from zero) via `math.floor(n + 0.5)` rather than relying on Python's default round-to-even `round()`.
- **Lump Sum Date:** While the prompt states "on a date of your choosing", injecting the lump sum at the very start (`client.as_of_date + 1 day`) is mathematically optimal for enabling feasibility across all future dates.
- **Infeasible Due to Lack of Drafts:** If an offer is infeasible and the client has no future drafts, the monthly increment solution is fundamentally impossible. In this edge case, it correctly returns `within_guardrail=False` and an amount of `0` cents rather than crashing.
- **Lexicographical Tie-breaking:** If two payment counts `k` collect the fee equally fast, the algorithm breaks the tie by favoring the one with the lowest early creditor payments (smaller `k` padded with zeros implies smaller early outlay).