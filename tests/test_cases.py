"""Example expectations for the four provided cases.

These FAIL until you implement feasibility/engine.py::evaluate_offer. Treat them
as the minimum bar — your own test suite should go well beyond these. They do not
pin an exact schedule (several valid schedules may exist); they assert the
verdict, the pay shape, and the Part 2 minima.
"""

from __future__ import annotations

from datetime import date

import pytest

from feasibility.engine import evaluate_offer
from feasibility.models import load_case


def _run(case: str):
    client, offer, rules = load_case(f"cases/{case}")
    return evaluate_offer(client, offer, rules)


def test_case1_feasible_even():
    r = _run("case1_feasible_even")
    assert r.feasible is True
    assert r.pay_shape_used == "even"
    assert r.schedule is not None
    # balance must never go negative
    assert all(row.balance_cents >= 0 for row in r.schedule)


def test_case2_infeasible_minima():
    r = _run("case2_infeasible_minima")
    assert r.feasible is False
    af = r.additional_funds
    assert af is not None
    assert af.lump_sum.amount_cents == 10000
    assert af.lump_sum.within_guardrail is True
    assert af.monthly_increment.amount_cents == 2500
    assert af.monthly_increment.num_drafts == 5
    assert af.monthly_increment.within_guardrail is True


def test_case3_requires_balloon():
    r = _run("case3_balloon")
    assert r.feasible is True
    # this creditor allows ballooning; the solver defers payment into a final balloon
    assert r.pay_shape_used == "balloon"


def test_case4_tiered_minimums():
    r = _run("case4_tiers")
    assert r.feasible is True
    assert r.pay_shape_used == "staircase"
    # payments 7+ must respect the $50 tier floor
    payments = [row.creditor_payment_cents for row in r.schedule if row.creditor_payment_cents > 0]
    assert all(p >= 5000 for p in payments[6:])

from feasibility.models import Client, Offer, CreditorRules, LedgerEntry

def test_custom_infeasible_zero_drafts():
    # An offer that fails and has no drafts in the future
    client = Client(
        draft_amount_cents=10000, draft_day=1,
        first_draft_date=date(2025, 1, 1),
        last_draft_date=date(2025, 12, 1), # Horizon is 2025-12-01
        as_of_date=date(2026, 1, 1), # No future drafts!
        current_balance_cents=5000,
        ledger=[]
    )
    offer = Offer(
        creditor="TestCo", current_balance_cents=20000, original_balance_cents=20000,
        settlement_pct=0.5, first_payment_date=date(2026, 1, 31)
    )
    rules = CreditorRules(
        max_terms=1, max_payments=1, min_payment_cents=2500, max_token_pays=1,
        min_payment_tiers=[], even_pays=True, is_ballooning_allowed=False,
        max_segments=1, bank_fee_cents=500, program_fee_pct=0.1
    )
    r = evaluate_offer(client, offer, rules)
    assert r.feasible is False
    assert r.additional_funds is not None
    assert r.additional_funds.monthly_increment.amount_cents == 0
    assert r.additional_funds.monthly_increment.within_guardrail is False

def test_custom_fractional_rounding():
    # Test round half up
    # 0.5 * 10001 = 5000.5 -> 5001
    client = Client(
        draft_amount_cents=20000, draft_day=1,
        first_draft_date=date(2026, 1, 1),
        last_draft_date=date(2026, 6, 1),
        as_of_date=date(2025, 12, 31),
        current_balance_cents=0,
        ledger=[LedgerEntry(date=date(2026, 1, 1), amount_cents=20000, type="credit")]
    )
    offer = Offer(
        creditor="TestCo", current_balance_cents=10001, original_balance_cents=10001,
        settlement_pct=0.5, first_payment_date=date(2026, 1, 31)
    )
    rules = CreditorRules(
        max_terms=1, max_payments=1, min_payment_cents=1000, max_token_pays=1,
        min_payment_tiers=[], even_pays=True, is_ballooning_allowed=False,
        max_segments=1, bank_fee_cents=0, program_fee_pct=0.1
    )
    r = evaluate_offer(client, offer, rules)
    assert r.feasible is True
    assert r.schedule[0].creditor_payment_cents == 5001 # 5000.5 rounded half up
    assert r.schedule[0].program_fee_cents == 1000 # 1000.1 rounded half up -> 1000
