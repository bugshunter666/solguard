"""Unit tests. No network: everything runs against captured payloads in tests/fixtures/."""

from __future__ import annotations

import json
import pathlib
import unittest

from solguard.jupiter import parse_prices, parse_quote
from solguard.risk import (
    CAUTION,
    DANGER,
    HIGH_RISK,
    LOW,
    UNKNOWN,
    Assessment,
    TokenSnapshot,
    assess,
    summarise,
    verdict_for,
)
from solguard.rpc import parse_mint_account, parse_token_accounts

FIXTURES = pathlib.Path(__file__).parent / "fixtures"


def load(name: str):
    return json.loads((FIXTURES / name).read_text())


def snapshot(**kwargs) -> TokenSnapshot:
    defaults = dict(mint="So11111111111111111111111111111111111111112", decimals=6, raw_amount=1_000_000)
    defaults.update(kwargs)
    return TokenSnapshot(**defaults)


class AddressTest(unittest.TestCase):
    def test_accepts_real_addresses(self):
        from solguard.cli import is_address

        self.assertTrue(is_address("5762vxcc86gS4jtndhySs6b73RJCTuWuGJtYdu7pTKqo"))
        self.assertTrue(is_address("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"))

    def test_rejects_junk(self):
        from solguard.cli import is_address

        self.assertFalse(is_address("not-a-wallet"))
        self.assertFalse(is_address("9F8J..pump"))
        self.assertFalse(is_address(""))
        self.assertFalse(is_address("0OIl" * 8))  # characters base58 never uses


class ParseTokenAccountsTest(unittest.TestCase):
    def test_parses_amounts_and_mints(self):
        payload = load("token_accounts_spl.json")
        accounts = parse_token_accounts(payload, "spl")
        self.assertEqual(len(accounts), 3)
        first = accounts[0]
        self.assertEqual(first.mint, "9neVeRePK8FSm4z8vX33MSNxoWm8Z5WeSHa9CBZhnDa6")
        self.assertEqual(first.raw_amount, 20_000_000_000_000)
        self.assertEqual(first.decimals, 9)
        self.assertAlmostEqual(first.ui_amount, 20_000.0)

    def test_ignores_malformed_entries(self):
        payload = {"result": {"value": [{"account": {}}, {"account": {"data": {"parsed": {}}}}]}}
        self.assertEqual(parse_token_accounts(payload, "spl"), [])


class ParseMintAccountTest(unittest.TestCase):
    def setUp(self):
        fixture = load("mint_accounts.json")
        self.requested = fixture["requested"]
        self.values = fixture["response"]["result"]["value"]

    def test_plain_spl_mint(self):
        info = parse_mint_account(self.requested[0], self.values[0])
        self.assertIsNotNone(info)
        self.assertEqual(info.program, "spl")
        self.assertIsNone(info.mint_authority)
        self.assertEqual(info.extensions, [])

    def test_spl_mint_with_authorities(self):
        index = self.requested.index("5oSoANcLqQjEZ31ngvMmsd71LPUndwhKTe8bMmCysBMe")
        info = parse_mint_account(self.requested[index], self.values[index])
        self.assertEqual(info.program, "spl")
        self.assertEqual(info.mint_authority, "C81SSr2Jr2tNpgyvu5MRzW8QiVTjxUahJrXo7MFjLNEN")
        self.assertEqual(info.freeze_authority, "C81SSr2Jr2tNpgyvu5MRzW8QiVTjxUahJrXo7MFjLNEN")

    def test_revoked_authorities_read_as_none(self):
        info = parse_mint_account(self.requested[0], self.values[0])
        self.assertIsNone(info.mint_authority)
        self.assertIsNone(info.freeze_authority)

    def test_token_2022_extensions(self):
        info = parse_mint_account(self.requested[2], self.values[2])
        self.assertEqual(info.program, "token-2022")
        self.assertIn("permanentDelegate", info.extensions)
        self.assertIn("transferHook", info.extensions)
        self.assertIn("transferFeeConfig", info.extensions)
        self.assertIsNotNone(info.extension("permanentDelegate"))

    def test_missing_account_is_none(self):
        self.assertIsNone(parse_mint_account("missing", None))


class ParseJupiterTest(unittest.TestCase):
    def test_quote_ok(self):
        fixture = load("quote_ok.json")
        quote = parse_quote(fixture["body"])
        self.assertTrue(quote.ok)
        self.assertEqual(quote.out_amount_raw, 198)
        self.assertIsNotNone(quote.hops)

    def test_quote_not_tradable(self):
        quote = parse_quote(load("quote_not_tradable.json")["body"])
        self.assertFalse(quote.ok)
        self.assertEqual(quote.error_code, "TOKEN_NOT_TRADABLE")

    def test_quote_no_routes(self):
        quote = parse_quote(load("quote_no_routes.json")["body"])
        self.assertFalse(quote.ok)
        self.assertEqual(quote.error_code, "NO_ROUTES_FOUND")

    def test_prices(self):
        prices = parse_prices(load("prices.json")["body"])
        self.assertEqual(len(prices), 2)
        self.assertAlmostEqual(prices["EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"].usd_price, 1.0, places=2)
        self.assertGreater(prices["2jUSPvEuxSxJ6nGpUHyXVAcNxyhugPC1iBeNjhTXzAUy"].liquidity, 0)


class ScoringTest(unittest.TestCase):
    def test_not_tradable_is_danger_and_zero(self):
        assessment = assess(snapshot(quote_error="TOKEN_NOT_TRADABLE", usd_price=0.5))
        self.assertEqual(assessment.verdict, DANGER)
        self.assertEqual(assessment.score, 0)
        self.assertIn("no_market", assessment.codes())

    def test_no_routes_is_danger(self):
        assessment = assess(snapshot(quote_error="NO_ROUTES_FOUND", usd_price=1.0))
        self.assertEqual(assessment.verdict, DANGER)
        self.assertIn("no_exit_route", assessment.codes())

    def test_clean_token_is_low(self):
        assessment = assess(
            snapshot(
                usd_price=2.0,
                liquidity=500_000,
                quote_ok=True,
                quote_out_raw=2_000_000,
                quote_impact_pct=0.1,
            )
        )
        self.assertEqual(assessment.verdict, LOW)
        self.assertGreaterEqual(assessment.score, 80)

    def test_mint_authority_costs_points(self):
        clean = assess(snapshot(quote_ok=True, quote_out_raw=1_000_000, usd_price=1.0, liquidity=10**6))
        risky = assess(
            snapshot(
                quote_ok=True,
                quote_out_raw=1_000_000,
                usd_price=1.0,
                liquidity=10**6,
                mint_authority="Creator111",
            )
        )
        self.assertLess(risky.score, clean.score)
        self.assertIn("mint_authority", risky.codes())

    def test_honeypot_exit_collapse(self):
        # Paper value $10.00, but the sell route only returns $0.50.
        assessment = assess(
            snapshot(
                decimals=6,
                raw_amount=10_000_000,
                usd_price=1.0,
                quote_ok=True,
                quote_out_raw=500_000,
                liquidity=10**6,
            )
        )
        self.assertIn("exit_value_collapse", assessment.codes())
        self.assertIn(assessment.verdict, (HIGH_RISK, DANGER))

    def test_permanent_delegate_is_high(self):
        assessment = assess(
            snapshot(
                quote_ok=True,
                quote_out_raw=1_000_000,
                usd_price=1.0,
                liquidity=10**6,
                program="token-2022",
                extensions=["permanentDelegate"],
                extension_state={"permanentDelegate": {"delegate": "Evil111"}},
            )
        )
        self.assertIn("permanent_delegate", assessment.codes())
        self.assertLess(assessment.score, 80)

    def test_no_routes_on_dust_is_not_danger(self):
        assessment = assess(snapshot(decimals=6, raw_amount=1, quote_error="NO_ROUTES_FOUND", usd_price=0.0))
        self.assertNotEqual(assessment.verdict, DANGER)

    def test_unmeasured_token_is_unknown_not_low(self):
        assessment = assess(snapshot())  # no price, no quote test
        self.assertEqual(assessment.verdict, UNKNOWN)
        self.assertIsNone(assessment.score)
        self.assertIn("not_quoted", assessment.codes())

    def test_fast_mode_with_price_still_scores(self):
        assessment = assess(snapshot(usd_price=1.0))  # priced but sell route untested
        self.assertIsNotNone(assessment.score)
        self.assertIn("not_quoted", assessment.codes())

    def test_verdict_bands(self):
        self.assertEqual(verdict_for(95), LOW)
        self.assertEqual(verdict_for(80), LOW)
        self.assertEqual(verdict_for(79), CAUTION)
        self.assertEqual(verdict_for(55), CAUTION)
        self.assertEqual(verdict_for(54), HIGH_RISK)
        self.assertEqual(verdict_for(25), HIGH_RISK)
        self.assertEqual(verdict_for(24), DANGER)


class SummaryTest(unittest.TestCase):
    def test_trapped_share_ignores_unpriced_tokens(self):
        priced = Assessment(score=90, verdict=LOW, findings=[], nominal_usd=10.0, exit_usd=9.0)
        unknown = Assessment(score=None, verdict=UNKNOWN, findings=[], nominal_usd=None, exit_usd=None)
        summary = summarise([priced, unknown], sol_balance=1.0, sol_usd=57.0)
        self.assertAlmostEqual(summary.nominal_usd, 10.0)
        self.assertAlmostEqual(summary.exit_usd, 9.0)
        self.assertAlmostEqual(summary.trapped_share, 0.10)
        self.assertEqual(summary.unverified_count, 1)
        self.assertEqual(summary.token_count, 2)

    def test_all_trapped_is_danger(self):
        stuck = Assessment(score=0, verdict=DANGER, findings=[], nominal_usd=50.0, exit_usd=0.0)
        summary = summarise([stuck], sol_balance=0.0, sol_usd=0.0)
        self.assertEqual(summary.verdict, DANGER)
        self.assertEqual(summary.counts[DANGER], 1)

    def test_empty_wallet(self):
        summary = summarise([], sol_balance=0.0, sol_usd=None)
        self.assertEqual(summary.token_count, 0)
        self.assertIsNone(summary.trapped_share)
        self.assertEqual(summary.verdict, CAUTION)


if __name__ == "__main__":
    unittest.main()
