"""Offline regression tests; run with Python 3.10+ and the script's dependencies.

No market data is fetched and no email is sent. Synthetic main() artifacts go
into a temporary directory. BT_TEST_SOURCE optionally selects another copy.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('MPLBACKEND', 'Agg')
os.environ.setdefault('MPLCONFIGDIR', str(Path(tempfile.gettempdir()) / 'behavioral-trading-test-mpl'))
import numpy as np
import pandas as pd

SOURCE = Path(os.environ.get('BT_TEST_SOURCE', str(Path(__file__).resolve().parents[1] / 'behavioral_trading.py')))
spec = importlib.util.spec_from_file_location('behavioral_review_target', SOURCE)
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)


def config(**kwargs):
    kwargs.setdefault('ticker', 'TEST')
    return m.Config(**kwargs)


def market(close):
    c = np.asarray(close, dtype=float)
    return pd.DataFrame({'Open': c, 'High': c + 1, 'Low': c - 1,
                         'Close': c, 'Volume': np.full(len(c), 1000)},
                        index=pd.bdate_range('2023-01-02', periods=len(c)))


class ReviewTests(unittest.TestCase):
    def test_syntax(self):
        compile(SOURCE.read_text(), str(SOURCE), 'exec')

    def test_rsi_rising_prices_should_be_100(self):
        self.assertAlmostEqual(m.indicators(market(np.arange(100, 160))).RSI.iloc[-1], 100)

    def test_rsi_falling_prices_is_zero(self):
        self.assertAlmostEqual(m.indicators(market(np.arange(160, 100, -1))).RSI.iloc[-1], 0)

    def test_rsi_flat_prices_is_neutral(self):
        self.assertAlmostEqual(m.indicators(market(np.full(60, 100))).RSI.iloc[-1], 50)

    def test_cpt_certain_gain_has_full_weight(self):
        self.assertAlmostEqual(m.cpt_value(np.full(20, .01)), .01 ** .88)

    def test_cpt_certain_loss_has_full_weight(self):
        self.assertAlmostEqual(m.cpt_value(np.full(20, -.01)), -2.25 * .01 ** .88)

    def test_cpt_largest_gain_must_affect_result(self):
        a = m.cpt_value([.01] * 19 + [.1])
        b = m.cpt_value([.01] * 19 + [1.0])
        self.assertGreater(b, a)

    def test_drawdown_trigger_must_preserve_loss(self):
        x = market([100, 110, 66, 66])
        with patch.object(m, 'tech_score', new=lambda row: 1.):
            result, metrics = m.backtest(x, False, dd_limit=.25, cost_bps=0)
        self.assertAlmostEqual(result.Return.iloc[2], -.4)
        self.assertAlmostEqual(metrics['Max Drawdown'], -.4)

    def test_transaction_costs_and_signal_lag(self):
        with patch.object(m, 'tech_score', new=lambda row: 1.):
            result, _ = m.backtest(market([100, 100, 100, 100]), False)
        np.testing.assert_array_equal(result.Position, [0, 1, 1, 1])
        np.testing.assert_allclose(result.Return, [0, -.001, 0, 0])

    def test_entry_cannot_collect_gap_before_open(self):
        with patch.object(m, 'tech_score', new=lambda row: 1.):
            result, _ = m.backtest(market([100, 150, 150]), False, cost_bps=0)
        self.assertAlmostEqual(result.Equity.iloc[-1], 1.)

    def test_holding_compounds_open_gap_and_intraday_return(self):
        x = market([100, 110, 120])
        x['Open'] = [100, 90, 100]
        x['Low'] = x[['Open', 'Close']].min(axis=1) - 1
        with patch.object(m, 'tech_score', new=lambda row: 1.):
            result, _ = m.backtest(x, False, cost_bps=0)
        self.assertAlmostEqual(result.Return.iloc[1], 110/90-1)
        self.assertAlmostEqual(result.Return.iloc[2], 120/110-1)
        self.assertAlmostEqual(result.Equity.iloc[-1], 120/90)

    def test_exit_must_keep_overnight_gap(self):
        x = market([100, 100, 50, 50])
        with patch.object(m, 'tech_score', new=lambda row: 1. if row.name == x.index[0] else -1.):
            result, _ = m.backtest(x, False, cost_bps=0)
        self.assertEqual(result.Position.iloc[2], 0)
        self.assertAlmostEqual(result.Return.iloc[2], -.5)

    def test_drawdown_liquidation_keeps_next_gap_and_exit_cost(self):
        x = market([100, 100, 60, 30, 200])
        with patch.object(m, 'tech_score', new=lambda row: 1.):
            result, _ = m.backtest(x, False, dd_limit=.25, cost_bps=100)
        np.testing.assert_array_equal(result.Position, [0, 1, 1, 0, 0])
        self.assertAlmostEqual(result.Equity.iloc[-1], .99 * .6 * .5 * .99)

    def test_backtest_is_unchanged_by_future_crash(self):
        x = market([100, 110, 120, 30, 30])
        with patch.object(m, 'tech_score', new=lambda row: 1.):
            before, _ = m.backtest(x.iloc[:3], False, cost_bps=0)
            after, _ = m.backtest(x, False, cost_bps=0)
        pd.testing.assert_frame_equal(before, after.iloc[:3])

    def test_drawdown_includes_initial_capital(self):
        x = market([100, 100, 100])
        with patch.object(m, 'tech_score', new=lambda row: 1.):
            _, metrics = m.backtest(x, False, cost_bps=100)
        self.assertAlmostEqual(metrics['Max Drawdown'], -.01)

    def test_invalid_backtest_arguments(self):
        for kwargs in [{'dd_limit': 0}, {'dd_limit': 1}, {'dd_limit': np.nan}, {'cost_bps': -1}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                m.backtest(market([100, 100, 100]), False, **kwargs)

    def test_cpt_mixed_gain_and_loss_use_total_probability(self):
        actual = m.cpt_value([.02] * 10 + [-.01] * 10)
        def weight(p, g):
            return p**g / (p**g + (1-p)**g)**(1/g)
        expected = weight(.5, .61)*.02**.88 - 2.25*weight(.5, .69)*.01**.88
        self.assertAlmostEqual(actual, expected)

    def test_indicators_do_not_use_future_prices(self):
        x = market(100 * np.exp(np.cumsum(np.random.default_rng(42).normal(0, .01, 400))))
        pd.testing.assert_frame_equal(m.indicators(x.iloc[:300]), m.indicators(x).iloc[:300])

    def test_prices_support_yfinance_multiindex(self):
        x = market([100, 101, 102])
        raw = x.copy()
        raw.columns = pd.MultiIndex.from_product([raw.columns, ['TEST']])
        with patch.object(m.yf, 'download', return_value=raw):
            pd.testing.assert_frame_equal(m.prices(config()), x)

    def test_empty_download_is_rejected(self):
        with patch.object(m.yf, 'download', return_value=pd.DataFrame()):
            with self.assertRaises(RuntimeError):
                m.prices(config())

    def test_all_nan_download_is_rejected(self):
        with patch.object(m.yf, 'download', return_value=market([np.nan] * 60)):
            with self.assertRaises(RuntimeError):
                m.prices(config())

    def test_invalid_ohlcv_downloads_are_rejected(self):
        for invalid in ['duplicate_dates', 'zero_price', 'inconsistent_range', 'missing_column', 'negative_volume']:
            x = market([100, 101, 102])
            if invalid == 'duplicate_dates': x.index = [x.index[0]] * 3
            elif invalid == 'zero_price': x.loc[x.index[0], 'Close'] = 0
            elif invalid == 'inconsistent_range': x.loc[x.index[0], 'High'] = 50
            elif invalid == 'missing_column': x = x.drop(columns='Open')
            else: x.loc[x.index[0], 'Volume'] = -1
            with self.subTest(invalid=invalid), patch.object(m.yf, 'download', return_value=x):
                with self.assertRaises(RuntimeError): m.prices(config())

    def test_main_short_history_has_clear_error(self):
        for n in [2, 49, 50, 51, 125, 199, 200]:
            with self.subTest(n=n), patch.object(m.yf, 'download', return_value=market(np.full(n, 100))), \
                 patch.object(m.yf, 'Ticker', side_effect=AssertionError('Should reject before fundamentals')):
                with self.assertRaisesRegex(RuntimeError, '201 gültige Handelstage'):
                    m.main(config())

    def test_loss_to_profit_is_not_negative_growth(self):
        class FakeTicker:
            def get_info(self): return {}
            quarterly_income_stmt = pd.DataFrame([[10, 5, 0, -5, -10]], index=['Net Income'])
            quarterly_cashflow = pd.DataFrame()
        with patch.object(m.yf, 'Ticker', return_value=FakeTicker()):
            _, score, notes = m.fundamentals('TEST')
        self.assertGreater(score, 0, notes)

    def test_worsening_loss_is_negative_growth(self):
        class FakeTicker:
            def get_info(self): return {}
            quarterly_income_stmt = pd.DataFrame([[-20, -5, 0, 5, -10]], index=['Net Income'])
            quarterly_cashflow = pd.DataFrame()
        with patch.object(m.yf, 'Ticker', return_value=FakeTicker()):
            _, score, _ = m.fundamentals('TEST')
        self.assertLess(score, 0)

    def test_zero_base_fundamentals_are_not_divided(self):
        class FakeTicker:
            def get_info(self): return {}
            quarterly_income_stmt = pd.DataFrame([[10, 5, 0, -5, 0]], index=['Net Income'])
            quarterly_cashflow = pd.DataFrame()
        with patch.object(m.yf, 'Ticker', return_value=FakeTicker()):
            _, score, notes = m.fundamentals('TEST')
        self.assertGreater(score, 0)
        self.assertTrue(any('Vorjahreswert 0' in note for note in notes))

    def test_missing_quarter_must_not_shift_yoy_comparison(self):
        dates = pd.to_datetime(['2025-12-31','2025-09-30','2025-06-30','2025-03-31','2024-12-31','2024-09-30'])
        class FakeTicker:
            def get_info(self): return {}
            quarterly_income_stmt = pd.DataFrame([[10, 9, 8, 7, np.nan, 1]], index=['Net Income'], columns=dates)
            quarterly_cashflow = pd.DataFrame()
        with patch.object(m.yf, 'Ticker', return_value=FakeTicker()):
            _, score, _ = m.fundamentals('TEST')
        self.assertEqual(score, 0)

    def test_fundamental_quarters_are_sorted(self):
        dates = pd.to_datetime(['2024-12-31','2025-03-31','2025-06-30','2025-09-30','2025-12-31'])
        class FakeTicker:
            def get_info(self): return {}
            quarterly_income_stmt = pd.DataFrame([[1, 2, 3, 4, 5]], index=['Net Income'], columns=dates)
            quarterly_cashflow = pd.DataFrame()
        with patch.object(m.yf, 'Ticker', return_value=FakeTicker()):
            _, score, _ = m.fundamentals('TEST')
        self.assertGreater(score, 0)

    def test_cashflow_cannot_mix_quarters(self):
        class FakeTicker:
            def get_info(self): return {}
            quarterly_income_stmt = pd.DataFrame()
            quarterly_cashflow = pd.DataFrame([[30, 20], [np.nan, -10]], index=['Operating Cash Flow','Capital Expenditure'])
        with patch.object(m.yf, 'Ticker', return_value=FakeTicker()):
            facts, score, _ = m.fundamentals('TEST')
        self.assertNotIn('latest_quarter_fcf', facts)
        self.assertEqual(score, 0)

    def test_missing_capex_is_not_zero(self):
        class FakeTicker:
            def get_info(self): return {}
            quarterly_income_stmt = pd.DataFrame()
            quarterly_cashflow = pd.DataFrame([[30]], index=['Operating Cash Flow'])
        with patch.object(m.yf, 'Ticker', return_value=FakeTicker()):
            facts, score, _ = m.fundamentals('TEST')
        self.assertNotIn('latest_quarter_fcf', facts)
        self.assertEqual(score, 0)

    def test_monte_carlo_reproducible_and_finite(self):
        x = market(100 * np.exp(np.cumsum(np.random.default_rng(5).normal(0, .01, 400))))
        cfg = config(mc_paths=1000, mc_days=30)
        a, t1 = m.monte_carlo(x, cfg)
        b, t2 = m.monte_carlo(x, cfg)
        self.assertEqual(a, b)
        np.testing.assert_array_equal(t1, t2)
        self.assertTrue(np.isfinite(list(a.values())).all())
        self.assertTrue(0 <= a['prob_loss'] <= 1)

    def test_monte_carlo_rejects_bad_sample_and_config(self):
        for n in [0, 1, 2]:
            with self.subTest(n=n), self.assertRaises(ValueError):
                m.monte_carlo(market([100] * n), config())
        for setting in [{'mc_paths': 0}, {'mc_days': 0}, {'mc_days': 1.5}]:
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                m.monte_carlo(market([100] * 3), config(**setting))

    def test_monte_carlo_cannot_lose_more_than_total_capital(self):
        _, terminal = m.monte_carlo(market([100, 1, 100, 1]), config(mc_paths=100, mc_days=10))
        self.assertTrue((terminal >= -1).all())

    def test_full_main_offline_default_simulation_size(self):
        x = market(100 * np.exp(np.cumsum(np.random.default_rng(7).normal(.0003, .015, 800))))
        class FakeTicker:
            def get_info(self): return {'forwardPE': 35, 'marketCap': 1e12}
            quarterly_income_stmt = pd.DataFrame([[120, 115, 110, 105, 100], [12, 11, 10, 9, 8]],
                                                 index=['Total Revenue', 'Net Income'])
            quarterly_cashflow = pd.DataFrame([[30], [-10]], index=['Operating Cash Flow', 'Capital Expenditure'])
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config(output_dir=tmp)
            with patch.object(m.yf, 'download', return_value=x), \
                 patch.object(m.yf, 'Ticker', return_value=FakeTicker()), \
                 patch.object(m, 'email_report', return_value=False) as mail, \
                 patch('socket.socket', side_effect=AssertionError('Network prohibited')), \
                 contextlib.redirect_stdout(io.StringIO()):
                m.main(cfg)
            files = list(Path(tmp).iterdir())
            self.assertEqual(len(files), 12)
            self.assertTrue(all(f.stat().st_size > 0 for f in files))
            self.assertEqual(len(pd.read_csv(Path(tmp) / 'test_monte_carlo.csv')), 10000)
            for name in ['technical', 'hybrid', 'buy_and_hold']:
                table = pd.read_csv(Path(tmp) / f'test_{name}_backtest.csv')
                self.assertTrue(np.isfinite(table[['Return', 'Equity', 'Drawdown']]).all().all())
            mail.assert_not_called()


class GeneralizationTests(unittest.TestCase):
    def test_ticker_is_required_without_hidden_position(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            m.parse_config([])
        self.assertEqual(error.exception.code, 2)
        cfg = m.parse_config(['--ticker', 'sap.de'])
        self.assertEqual(cfg.ticker, 'SAP.DE')
        self.assertIsNone(cfg.entry_price)
        self.assertIsNone(cfg.shares)
        self.assertFalse(cfg.send_email)

    def test_config_file_and_cli_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'config.json'
            path.write_text(json.dumps({'ticker': 'SAP.DE', 'entry_price': 80, 'currency': 'EUR', 'mc_days': 30}))
            cfg = m.parse_config(['--config', str(path), '--ticker', 'MSFT', '--mc-days', '60', '--no-fundamentals'])
        self.assertEqual(cfg.ticker, 'MSFT')
        self.assertEqual(cfg.entry_price, 80)
        self.assertEqual(cfg.mc_days, 60)
        self.assertEqual(cfg.currency, 'EUR')
        self.assertFalse(cfg.include_fundamentals)

    def test_invalid_json_and_unknown_config_are_rejected(self):
        for contents in ['[]', '{', '{"ticker":"MSFT","typo":1}', '{"ticker":"MSFT","entry_price":"80"}']:
            with self.subTest(contents=contents), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / 'config.json'; path.write_text(contents)
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    m.parse_config(['--config', str(path)])

    def test_invalid_config_values_are_rejected(self):
        cases = [{'ticker': ''}, {'ticker': '../../x'}, {'ticker': 'MSFT SAP.DE'}, {'entry_price': 0},
                 {'entry_price': float('nan')}, {'shares': 10}, {'currency': '$'}, {'seed': -1},
                 {'send_email': 'false'}, {'output_dir': ''}, {'mc_paths': True}]
        for values in cases:
            with self.subTest(values=values), self.assertRaises(ValueError):
                config(**values)

    def test_special_tickers_have_safe_output_slugs(self):
        self.assertEqual(m.ticker_slug('SAP.DE'), 'sap.de')
        self.assertEqual(m.ticker_slug('BTC-USD'), 'btc-usd')
        self.assertEqual(m.ticker_slug('^GSPC'), 'gspc')

    def test_version_works_without_a_ticker(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as error:
            m.parse_config(['--version'])
        self.assertEqual(error.exception.code, 0)
        self.assertIn(m.__version__, output.getvalue())

    def test_reports_for_multiple_instruments_without_entry_or_fundamentals(self):
        x = market(100 * np.exp(np.cumsum(np.random.default_rng(42).normal(.0002, .01, 320))))
        for ticker in ['SAP.DE', 'BTC-USD', '^GSPC']:
            with self.subTest(ticker=ticker), tempfile.TemporaryDirectory() as tmp:
                cfg = config(ticker=ticker, output_dir=tmp, include_fundamentals=False, mc_paths=20, mc_days=5)
                with patch.object(m.yf, 'download', return_value=x), \
                     patch.object(m, 'fundamentals', side_effect=AssertionError('Disabled')), \
                     patch.object(m, 'email_report') as mail, \
                     patch('socket.socket', side_effect=AssertionError('Network prohibited')), \
                     contextlib.redirect_stdout(io.StringIO()):
                    m.main(cfg)
                slug = m.ticker_slug(ticker)
                report = (Path(tmp) / f'{slug}_signal_report.txt').read_text()
                meta = json.loads((Path(tmp) / f'{slug}_run_metadata.json').read_text())
                self.assertIn(ticker, report)
                self.assertIn('Kein Referenz-Einstieg', report)
                self.assertIn('Kurswährung unbekannt', report)
                self.assertNotIn('$150', report)
                self.assertEqual(meta['ticker'], ticker)
                self.assertEqual(meta['version'], m.__version__)
                self.assertEqual(len(list(Path(tmp).iterdir())), 12)
                self.assertTrue(all(path.name.startswith(slug + '_') for path in Path(tmp).iterdir()))
                mail.assert_not_called()

    def test_entry_pnl_currency_and_explicit_email(self):
        x = market(np.linspace(80, 120, 320))
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config(ticker='SAP.DE', entry_price=100, shares=5, currency='EUR', send_email=True,
                         include_fundamentals=False, output_dir=tmp, mc_paths=20, mc_days=5)
            with patch.object(m.yf, 'download', return_value=x), patch.object(m, 'email_report', return_value=True) as mail, \
                 contextlib.redirect_stdout(io.StringIO()):
                m.main(cfg)
            report = (Path(tmp) / 'sap.de_signal_report.txt').read_text()
            self.assertIn('Kurs: 120.00 EUR', report)
            self.assertIn('Referenz-Einstieg: 100.00 EUR', report)
            self.assertIn('20.00%', report)
            self.assertIn('100.00 EUR (ohne Kosten/Steuern)', report)
            self.assertIn('SAP.DE', mail.call_args.args[0])
            mail.assert_called_once()

    def test_email_uses_generic_environment_and_no_real_smtp(self):
        env = {'BT_SMTP_HOST': 'smtp.example.invalid', 'BT_SMTP_USER': 'test', 'BT_SMTP_PASSWORD': 'test',
               'BT_EMAIL_TO': 'test@example.invalid'}
        with patch.dict(os.environ, env, clear=True), patch.object(m.smtplib, 'SMTP') as smtp:
            self.assertTrue(m.email_report('TEST', 'Synthetic report'))
        smtp.assert_called_once_with('smtp.example.invalid', 587, timeout=20)
        smtp.return_value.__enter__.return_value.send_message.assert_called_once()

    def test_cli_returns_a_clear_error_on_bad_data(self):
        output = io.StringIO()
        with patch.object(m.yf, 'download', return_value=pd.DataFrame()), contextlib.redirect_stderr(output):
            self.assertEqual(m.cli(['--ticker', 'MSFT']), 1)
        self.assertIn('Keine Kursdaten', output.getvalue())
        self.assertNotIn('Traceback', output.getvalue())

    def test_runtime_source_has_no_instrument_specific_branding(self):
        source = SOURCE.read_text()
        for token in ['AMZN', 'amzn_', 'Amazon', 'amazon_']:
            self.assertNotIn(token, source)


class VersionTests(unittest.TestCase):
    def test_increment_versions_and_changelog_together(self):
        tool = SOURCE.parent / 'tools' / 'bump_version.py'
        spec = importlib.util.spec_from_file_location('version_tool', tool)
        version_tool = importlib.util.module_from_spec(spec); spec.loader.exec_module(version_tool)
        for part, expected in [('patch', '3.3.1'), ('minor', '3.4.0'), ('major', '4.0.0')]:
            with self.subTest(part=part), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / 'behavioral_trading.py').write_text('__version__ = "3.3.0"\n')
                (root / 'CHANGELOG.md').write_text('# Changelog\n\n## [3.3.0]\n')
                old, new = version_tool.bump(root, part, '2026-12-31')
                self.assertEqual(old, '3.3.0')
                self.assertEqual(new, expected)
                self.assertIn(f'__version__ = "{expected}"', (root / 'behavioral_trading.py').read_text())
                self.assertIn(f'## [{expected}]', (root / 'CHANGELOG.md').read_text())


if __name__ == '__main__':
    print('Source:', SOURCE, flush=True)
    print('SHA256:', hashlib.sha256(SOURCE.read_bytes()).hexdigest(), flush=True)
    print('Python:', sys.version, flush=True)
    print('Dependencies:', {name: getattr(m, name).__version__ for name in ['np', 'pd', 'yf']}, flush=True)
    unittest.main(verbosity=2)
