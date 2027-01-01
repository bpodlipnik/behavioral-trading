"""Import and data-quality regression checks; all portfolio amounts are invented."""
import copy
import contextlib
from datetime import date
import importlib.util
import json
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("portfolio_data_target", ROOT / "research/portfolio_data.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


def synthetic_isin(i):
    prefix = f"ZZ{i:09d}"
    return next(prefix + str(c) for c in range(10) if m.valid_isin(prefix + str(c)))


def snapshot(count=17):
    return {"schema_version": 1, "valuation_date": "2026-12-30", "base_currency": "EUR",
            "cash": {"amount": "123.45", "currency": "EUR"},
            "positions": [{"name": f"Synthetic {i}", "isin": synthetic_isin(i), "quantity": "2.500000",
                           "market_value": "25.00", "currency": "EUR", "unit_price": "10.00",
                           "purchase_cost": "30.00", "average_cost": "12.00"} for i in range(count)]}


def source(i=0, **kwargs):
    return dict({"source_id": f"synthetic_{i}", "isin": synthetic_isin(i), "symbol": f"SYN{i}",
                 "currency": "EUR", "venue": "SYNTHETIC", "provider": "fixture", "price_kind": "market_close",
                 "source_url": "https://example.invalid/prices", "identity_source": "Synthetic test fixture",
                 "primary": True}, **kwargs)


def history(s=None, count=20):
    s = s or source()
    return {"schema_version": 1, **{k: s[k] for k in ("isin", "symbol", "currency", "price_kind", "provider")},
            "currency_evidence": "provider_metadata", "observations": [
                {"date": t.date().isoformat(), "close": 10 + i * .01, "adjusted_close": 10 + i * .01, "volume": 100}
                for i, t in enumerate(pd.bdate_range("2026-01-02", periods=count))]}


class PortfolioDataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def save(self, name, obj):
        path = self.root / name
        path.write_text(json.dumps(obj), encoding="utf-8")
        return path

    def load(self, obj): return m.load_portfolio(self.save("portfolio.json", obj))

    def test_imports_all_17_assets_and_fractional_shares_without_rounding_money(self):
        p = self.load(snapshot())
        self.assertEqual(p["position_count"], 17)
        self.assertEqual(p["securities_value"], "425.00")
        self.assertEqual(p["total_value"], "548.45")
        self.assertEqual(p["securities_value_minus_cost"], "-85.00")
        self.assertEqual(p["positions"][0]["quantity"], "2.500000")
        self.assertAlmostEqual(sum(x["weight_including_cash"] for x in p["positions"]) + p["cash"]["weight_including_cash"], 1)
        self.assertFalse(p["performance_return_calculated"])

    def test_isin_check_uses_known_external_checksum_examples(self):
        for isin in ("US0378331005", "DE000BASF111"):
            self.assertTrue(m.valid_isin(isin))
            self.assertFalse(m.valid_isin(isin[:-1] + str((int(isin[-1]) + 1) % 10)))
        for value in (None, "US037833100", "us0378331005", "123456789012"):
            self.assertFalse(m.valid_isin(value))

    def test_rejects_duplicate_or_invalid_isins(self):
        for bad in (synthetic_isin(0), "US0378331000"):
            p = snapshot(2); p["positions"][1]["isin"] = bad
            with self.assertRaises(ValueError): self.load(p)

    def test_rejects_missing_cash_date_currency_and_unknown_fields(self):
        for key in ("cash", "valuation_date", "base_currency"):
            p = snapshot(1); del p[key]
            with self.assertRaises(ValueError): self.load(p)
        p = snapshot(1); p["cash_value_typo"] = 1
        with self.assertRaises(ValueError): self.load(p)
        p = snapshot(1); p["valuation_date"] = "2026-02-30"
        with self.assertRaises(ValueError): self.load(p)

    def test_foreign_cash_or_market_values_require_prior_conversion(self):
        for where in ("cash", "position"):
            p = snapshot(1); (p["cash"] if where == "cash" else p["positions"][0])["currency"] = "USD"
            with self.assertRaisesRegex(ValueError, "FX"): self.load(p)

    def test_invalid_money_and_quantity_are_rejected(self):
        for value in (True, "NaN", "Infinity", "-1", "1e1000", "0.0000000000001"):
            p = snapshot(1); p["cash"]["amount"] = value
            with self.subTest(value=value), self.assertRaises(ValueError): self.load(p)
        p = snapshot(1); p["positions"][0]["quantity"] = "0"
        with self.assertRaises(ValueError): self.load(p)

    def test_rounding_check_exposes_mismatch_and_keeps_authoritative_value(self):
        p = snapshot(1); p["positions"][0]["market_value"] = "100.00"
        result = self.load(p)
        self.assertEqual(result["securities_value"], "100.00")
        self.assertFalse(result["positions"][0]["rounding_checks"]["unit_price"]["compatible_with_display_rounding"])

    def test_absent_cost_does_not_invent_zero_cost_or_return(self):
        p = snapshot(2); del p["positions"][1]["purchase_cost"]
        result = self.load(p)
        self.assertIsNone(result["purchase_cost"])
        self.assertIsNone(result["securities_value_minus_cost"])

    def test_duplicate_json_keys_are_rejected(self):
        path = self.root / "bad.json"; path.write_text('{"cash":1,"cash":2}')
        with self.assertRaisesRegex(ValueError, "Doppelter"): m.read_json(path)

    def test_source_mapping_rejects_wrong_currency_unheld_asset_and_two_primaries(self):
        p = self.load(snapshot(1))
        cases = [[{**source(), "currency": "USD"}], [source(1)], [source(), {**source(), "source_id": "another"}]]
        for rows in cases:
            with self.assertRaises(ValueError): m.load_sources(self.save("sources.json", {"schema_version": 1, "sources": rows}), p)

    def test_source_id_cannot_be_an_output_path(self):
        p = self.load(snapshot(1)); s = source(); s["source_id"] = "../escape"
        with self.assertRaises(ValueError): m.load_sources(self.save("sources.json", {"schema_version": 1, "sources": [s]}), p)

    def test_history_identity_and_currency_must_match_mapping(self):
        for key in ("isin", "currency", "symbol", "provider", "price_kind"):
            h = history(); h[key] = "WRONG"
            with self.assertRaises(ValueError): m.load_history(h, source(), date(2026, 12, 30))

    def test_history_dates_are_strict_unique_and_ordered(self):
        for mode in ("duplicate", "reversed", "intraday"):
            h = history(count=3)
            if mode == "duplicate": h["observations"][1]["date"] = h["observations"][0]["date"]
            if mode == "reversed": h["observations"].reverse()
            if mode == "intraday": h["observations"][0]["date"] += "T16:00:00Z"
            with self.assertRaises(ValueError): m.load_history(h, source(), date(2026, 12, 30))

    def test_future_prices_cannot_change_snapshot_quality(self):
        h = history(count=10); cutoff = date.fromisoformat(h["observations"][4]["date"])
        a, n = m.load_history(h, source(), cutoff)
        h["observations"][9]["close"] = -100000
        b, _ = m.load_history(h, source(), cutoff)
        pd.testing.assert_frame_equal(a, b); self.assertEqual(n, 5)

    def test_constant_stretch_and_adjusted_jump_are_blocked(self):
        h = history(count=20)
        for v in h["observations"]: v.update(close=10, adjusted_close=10)
        h["observations"][-1].update(close=20, adjusted_close=20)
        frame, _ = m.load_history(h, source(), date(2026, 12, 30))
        q = m.check_history(frame, date(2026, 12, 30), "market_close")
        self.assertIn("long_constant_close_stretch", q["blocking_flags"])
        self.assertIn("large_adjusted_return_requires_independent_review", q["blocking_flags"])

    def test_no_adjusted_prices_are_invented_from_raw_close(self):
        h = history()
        for v in h["observations"]: del v["adjusted_close"]
        frame, _ = m.load_history(h, source(), date(2026, 12, 30))
        q = m.check_history(frame, date(2026, 12, 30), "market_close")
        self.assertEqual(q["valid_adjusted_close_rows"], 0)
        self.assertIn("missing_or_nonpositive_adjusted_close", q["blocking_flags"])

    def test_raw_split_jump_does_not_replace_adjusted_returns(self):
        h = history(); h["observations"][10]["close"] = 100
        frame, _ = m.load_history(h, source(), date(2026, 12, 30))
        q = m.check_history(frame, date(2026, 12, 30), "market_close")
        self.assertEqual(q["large_adjusted_returns"], [])

    def test_nav_is_separate_from_market_close_and_same_provider_is_not_independent(self):
        frame, _ = m.load_history(history(), source(), date(2026, 12, 30))
        other = {**source(), "source_id": "second", "primary": False}
        q = m.compare_histories(source(), frame, other, frame)
        self.assertFalse(q["different_declared_provider"])
        other["provider"] = "second_provider"; other["price_kind"] = "nav"
        q = m.compare_histories(source(), frame, other, frame)
        self.assertTrue(q["different_declared_provider"])
        self.assertIsNone(q["max_absolute_relative_difference"])
        self.assertFalse(q["automatically_resolves_primary_quality_flags"])

    def test_crosscheck_reports_disagreement_without_replacing_primary(self):
        frame, _ = m.load_history(history(), source(), date(2026, 12, 30)); original = frame.copy()
        other = frame.copy(); other.close *= 2
        q = m.compare_histories(source(), frame, {**source(), "source_id": "second", "provider": "independent"}, other)
        self.assertEqual(q["status"], "disagreement_requires_review")
        self.assertAlmostEqual(q["max_absolute_relative_difference"], 1.)
        pd.testing.assert_frame_equal(frame, original)

    def test_joint_coverage_does_not_fill_missing_quotes_or_hide_missing_assets(self):
        frame, _ = m.load_history(history(count=5), source(), date(2026, 12, 30))
        other = frame.copy(); other.iloc[2] = np.nan
        q = m.joint_coverage({"A": frame, "B": other}, {"A", "B"})
        self.assertEqual(q["complete_price_dates"], 4)
        self.assertEqual(q["complete_adjacent_adjusted_return_rows"], 2)
        self.assertFalse(q["forward_filled"])
        self.assertFalse(m.joint_coverage({"A": frame}, {"A", "B"})["all_positions_included"])

    def test_17_position_end_to_end_and_failed_feed_do_not_truncate_inventory(self):
        p = self.save("portfolio.json", snapshot())
        s = source(); s["history_file"] = "missing.json"
        sources = self.save("sources.json", {"schema_version": 1, "sources": [s]})
        profile = self.save("profile.json", {"lookback_sessions": 1260, "horizon_sessions": 63, "min_evaluation_periods": 4})
        before = profile.read_bytes()
        r = m.audit(p, sources, self.root / "out", profile)
        self.assertEqual(r["portfolio"]["position_count"], 17)
        self.assertEqual(r["sources"][0]["status"], "unavailable_or_invalid_not_zero_history")
        self.assertEqual(r["profile_requirements"]["minimum_price_points"], 1514)
        self.assertFalse(r["optimization_run"]); self.assertFalse(r["ready_for_optimization"])
        self.assertEqual(profile.read_bytes(), before)

    def test_offline_import_does_not_invoke_network_adapter(self):
        p = self.save("portfolio.json", snapshot(1))
        with patch.object(m, "download_yahoo", side_effect=AssertionError("unexpected network")):
            r = m.audit(p, None, self.root / "out")
        self.assertEqual(r["portfolio"]["position_count"], 1)

    def test_live_adapter_currency_disagreement_is_rejected(self):
        import sys
        from types import SimpleNamespace
        frame = pd.DataFrame({"Close": [1.], "Adj Close": [1.]}, index=pd.to_datetime(["2026-12-30"]))
        fake = SimpleNamespace(history=lambda **_: frame, history_metadata={"symbol": "SYN0", "currency": "USD"})
        module = SimpleNamespace(set_tz_cache_location=lambda _: None, Ticker=lambda _: fake)
        s = {**source(), "provider": "yahoo"}
        with patch.dict(sys.modules, yfinance=module), self.assertRaisesRegex(ValueError, "Kurswährung"):
            m.download_yahoo(s, date(2026, 1, 1), date(2026, 12, 30), self.root)

    def test_numeric_overflow_is_flagged_and_remains_serializable(self):
        h = history(count=3)
        h["observations"][0]["adjusted_close"] = 1e-300
        h["observations"][1]["adjusted_close"] = 1e300
        frame, _ = m.load_history(h, source(), date(2026, 12, 30))
        q = m.check_history(frame, date(2026, 12, 30), "market_close")
        self.assertIn("nonfinite_or_minus_100_percent_adjusted_return", q["blocking_flags"])
        json.dumps(q, allow_nan=False)
        q = m.joint_coverage({"A": frame}, {"A"})
        self.assertEqual(q["complete_adjacent_adjusted_return_rows"], 0)

    def test_profile_currency_conflict_is_rejected_before_fetching(self):
        p = self.save("portfolio.json", snapshot(1))
        profile = self.save("profile.json", {"base_currency": "USD", "lookback_sessions": 1260,
                                               "horizon_sessions": 63, "min_evaluation_periods": 4})
        with patch.object(m, "download_yahoo", side_effect=AssertionError("unexpected network")), self.assertRaisesRegex(ValueError, "Basiswährung"):
            m.audit(p, None, self.root / "out", profile, True, "2020-01-01")

    def test_all_17_successful_feeds_are_retained_without_running_optimizer(self):
        p = self.save("portfolio.json", snapshot())
        rows = []
        for i in range(17):
            s = source(i); s["history_file"] = f"feed_{i}.json"
            self.save(s["history_file"], history(s))
            rows.append(s)
        sources = self.save("sources.json", {"schema_version": 1, "sources": rows})
        r = m.audit(p, sources, self.root / "out")
        self.assertTrue(r["joint_coverage"]["all_positions_included"])
        self.assertEqual(r["joint_coverage"]["available_primary_series"], 17)
        self.assertEqual(r["joint_coverage"]["complete_price_dates"], 20)
        self.assertEqual(len(r["sources"]), 17)
        self.assertFalse(r["optimization_run"])
        self.assertEqual(r["portfolio"]["cash"]["amount"], "123.45")

    def test_crosscheck_cannot_compare_other_security_or_currency(self):
        frame, _ = m.load_history(history(), source(), date(2026, 12, 30))
        for key in ("isin", "currency"):
            with self.assertRaises(ValueError):
                m.compare_histories(source(), frame, {**source(), key: "OTHER"}, frame)

    def test_console_entry_point_returns_success_code_not_a_report_object(self):
        p = self.save("portfolio.json", snapshot(1))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = m.cli(["--portfolio-json", str(p), "--output-dir", str(self.root / "out")])
        self.assertEqual(result, 0)
        self.assertIn("Positionen: 1", output.getvalue())


if __name__ == "__main__": unittest.main()
