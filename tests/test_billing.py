"""Unit tests for exact micro-USD PPE billing and infinite-budget protection."""

from __future__ import annotations

import math
import unittest

from src.billing import (
    BillingLedger,
    EVENT_ACTOR_START,
    EVENT_INTEL_EMITTED,
    EVENT_ITUNES_SEARCH,
    EVENT_RSS_PARSED,
    micro_usd_to_usd,
    normalize_budget_micro_usd,
)
from src.models import RadarConfig, parse_optional_budget_usd


class TestBilling(unittest.TestCase):
    def test_infinite_and_nan_budget_protection(self) -> None:
        self.assertIsNone(normalize_budget_micro_usd(None))
        self.assertIsNone(normalize_budget_micro_usd(float("inf")))
        self.assertIsNone(normalize_budget_micro_usd(float("-inf")))
        self.assertIsNone(normalize_budget_micro_usd(float("nan")))
        self.assertIsNone(parse_optional_budget_usd("inf"))
        self.assertIsNone(parse_optional_budget_usd("NaN"))
        self.assertIsNone(parse_optional_budget_usd(0))

        ledger = BillingLedger(max_budget_usd=float("inf"))
        self.assertTrue(ledger.is_unlimited)
        self.assertTrue(ledger.charge(EVENT_ACTOR_START, 1))
        self.assertTrue(ledger.charge(EVENT_RSS_PARSED, 5))
        self.assertFalse(ledger.budget_stopped)
        self.assertEqual(ledger.total_micro_usd, 55_000)

    def test_negative_budget_raises(self) -> None:
        with self.assertRaises(ValueError):
            normalize_budget_micro_usd(-0.01)

    def test_exact_micro_usd_arithmetic_and_soft_stop(self) -> None:
        recorded = []
        ledger = BillingLedger(
            max_budget_usd=0.025,  # 25,000 micro-USD
            charge_callback=lambda ev, cnt: recorded.append((ev, cnt)),
        )
        self.assertFalse(ledger.is_unlimited)
        self.assertEqual(ledger.budget_micro_usd, 25_000)

        self.assertTrue(ledger.charge(EVENT_ACTOR_START, 1))   # 5,000
        self.assertTrue(ledger.charge(EVENT_ITUNES_SEARCH, 1)) # 8,000 -> 13,000
        self.assertTrue(ledger.charge(EVENT_RSS_PARSED, 1))    # 10,000 -> 23,000
        self.assertFalse(ledger.charge(EVENT_INTEL_EMITTED, 1))  # needs 3,000 > 2,000
        self.assertTrue(ledger.budget_stopped)
        self.assertEqual(ledger.total_micro_usd, 23_000)
        self.assertEqual(ledger.total_usd, 0.023)
        self.assertEqual(ledger.remaining_micro_usd(), 2_000)
        self.assertEqual(
            recorded,
            [
                (EVENT_ACTOR_START, 1),
                (EVENT_ITUNES_SEARCH, 1),
                (EVENT_RSS_PARSED, 1),
            ],
        )

    def test_config_budget_from_env_infinity(self) -> None:
        cfg = RadarConfig.from_input({"query": "ai"}, env_max_charge_usd="inf")
        self.assertIsNone(cfg.max_budget_usd)

        cfg_bounded = RadarConfig.from_input(
            {"maxBudgetCents": 50},
            env_max_charge_usd="0.20",
        )
        self.assertTrue(math.isclose(cfg_bounded.max_budget_usd or 0.0, 0.20))
        self.assertEqual(micro_usd_to_usd(123_456), 0.123456)


if __name__ == "__main__":
    unittest.main()
