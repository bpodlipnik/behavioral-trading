"""Independent checks of the portfolio prototype, not economic efficacy tests."""
import contextlib
from dataclasses import asdict, replace
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('portfolio_research_target', ROOT / 'research/cpt_portfolio.py')
r = importlib.util.module_from_spec(spec); sys.modules[spec.name] = r; spec.loader.exec_module(r)


def profile(**kwargs):
    original = r.load_profile(ROOT / 'research/profiles/illustrative.json')
    return replace(original, horizon_sessions=5, lookback_sessions=50, min_evaluation_periods=2,
                   weight_step=.25, **kwargs)


def returns(count=76):
    rng = np.random.default_rng(42)
    return pd.DataFrame({'ASSET_A': rng.normal(.001, .01, count), 'ASSET_B': rng.normal(.0003, .003, count)},
                        index=pd.bdate_range('2020-01-02', periods=count))


class PreferenceTests(unittest.TestCase):
    def test_sure_return_has_the_same_certainty_equivalent(self):
        for value in [-.2, 0., .02, .2]:
            with self.subTest(value=value):
                self.assertAlmostEqual(r.certainty_equivalent(np.full(20, value), profile()), value)

    def test_value_is_monotone_bounded_and_continuous(self):
        p = profile(); x = np.linspace(-100, 100, 10001); value = r.value_function(x, p)
        self.assertTrue((np.diff(value) >= -1e-14).all())
        self.assertGreaterEqual(value.min(), -p.loss_aversion / p.loss_curvature)
        self.assertLessEqual(value.max(), 1 / p.gain_curvature)
        self.assertAlmostEqual(float(r.value_function(0., p)), 0.)
        eps = 1e-8
        self.assertAlmostEqual(float(r.value_function(eps, p)) / eps, 1., places=6)
        self.assertAlmostEqual(float(r.value_function(-eps, p)) / -eps, p.loss_aversion, places=6)

    def test_return_magnitude_is_not_removed_by_normalization(self):
        p = profile()
        self.assertGreater(r.cpt_utility(np.full(20, .04), p), r.cpt_utility(np.full(20, .02), p))

    def test_without_probability_distortion_value_is_average_value(self):
        p = profile(probability_weighting_gains=1., probability_weighting_losses=1.)
        values = np.array([-.1, -.02, .01, .04, .1])
        self.assertAlmostEqual(r.cpt_utility(values, p), r.value_function(values - p.reference_return, p).mean())

    def test_more_loss_aversion_reduces_value_of_same_mixed_lottery(self):
        values = np.tile([-.03, .04], 10)
        self.assertLess(r.cpt_utility(values, profile(loss_aversion=3.)), r.cpt_utility(values, profile(loss_aversion=1.)))

    def test_invalid_profiles_are_rejected(self):
        p = profile()
        for kwargs in [{'loss_aversion': 0}, {'gain_curvature': float('nan')}, {'weight_step': .3},
                       {'base_currency': 'usd'}, {'profile_type': 'personally_calibrated'},
                       {'horizon_sessions': True}, {'min_cash_weight': 2}, {'cash_annual_return': -1}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError): replace(p, **kwargs)


class AllocationTests(unittest.TestCase):
    def test_candidate_set_is_feasible_and_contains_fixed_baselines(self):
        p = profile(); weights = r.candidate_weights(2, p)
        np.testing.assert_allclose(weights.sum(axis=1), 1.)
        self.assertTrue((weights >= 0).all())
        self.assertTrue((weights[:, :-1] <= p.max_asset_weight + 1e-12).all())
        self.assertTrue(any(np.allclose(row, r.equal_allocation(2, p)) for row in weights))
        self.assertTrue(any(np.allclose(row, [0, 0, 1]) for row in weights))

    def test_overlarge_grid_is_rejected_before_enumeration(self):
        with self.assertRaisesRegex(ValueError, 'zu groß'):
            r.candidate_weights(4, replace(profile(), weight_step=.01))

    def test_exact_self_financing_costs_for_buy_sell_and_switch(self):
        cost = .01
        self.assertAlmostEqual(r.execution_scale([1, 0], [0, 1], 100), 1 / (1 + cost))
        self.assertAlmostEqual(r.execution_scale([0, 1], [1, 0], 100), 1 - cost)
        self.assertAlmostEqual(r.execution_scale([0, 1, 0], [1, 0, 0], 100), (1 - cost) / (1 + cost))
        self.assertEqual(r.execution_scale([.5, .5], [.5, .5], 100), 1.)
        self.assertEqual(r.execution_scale([1, 0], [0, 1], 0), 1.)

    def test_execution_scale_satisfies_funding_equation(self):
        p = profile(); weights = r.candidate_weights(2, p); current = np.array([.4, .3, .3])
        scale = r.execution_scale(weights, current, 100)
        np.testing.assert_allclose(scale + .01 * np.abs(scale[:, None] * weights[:, :-1] - current[:-1]).sum(axis=1), 1.)

    def test_joint_horizon_scenarios_preserve_calendar_blocks(self):
        p = profile(); data = returns(50)
        scenarios = r.historical_scenarios(data, p)
        self.assertEqual(scenarios.shape, (10, 3))
        np.testing.assert_allclose(scenarios[0, :2], (1 + data.iloc[:5]).prod().to_numpy() - 1)
        np.testing.assert_allclose(scenarios[:, -1], p.cash_horizon_return)

    def test_frontier_does_not_contain_strictly_dominated_candidates(self):
        means = np.array([.01, .02, .03, .01]); variances = np.array([0, .01, .02, .03])
        np.testing.assert_array_equal(r.mean_variance_frontier(means, variances), [0, 1, 2])

    def test_unrestricted_set_cannot_have_worse_in_sample_objective(self):
        p = profile(); weights = r.candidate_weights(2, p)
        result = r.optimize(r.historical_scenarios(returns(50), p), p, weights, [0, 0, 1])
        stats = result['statistics']
        self.assertGreaterEqual(stats.loc[result['cpt_index'], 'CPT Value'] + 1e-12,
                                stats.loc[result['frontier_index'], 'CPT Value'])


class ExecutionTests(unittest.TestCase):
    def test_every_decision_is_executed_and_every_horizon_is_complete(self):
        p = profile(); data = returns(); result = r.backtest(data, p)
        self.assertEqual(result['metadata']['complete_periods'], 5)
        self.assertEqual(len(result['decisions']), 5 * 4)
        self.assertEqual(len(result['periods']), 5 * 4)
        self.assertTrue((result['periods'].Sessions == 5).all())
        self.assertTrue((result['decisions']['Training End'] == result['decisions']['Decision Date']).all())
        self.assertTrue((result['decisions']['Decision Date'] < result['decisions']['Execution Date']).all())
        self.assertTrue(np.isfinite(result['decisions']['Actual Execution Cost Fraction']).all())

    def test_future_execution_returns_do_not_change_prior_decisions(self):
        p = profile(loss_aversion=1., reference_annual_return=0., cash_annual_return=0.)
        data = returns(); data['ASSET_A'] = .002; data['ASSET_B'] = .0002
        first = r.backtest(data, p)
        revised = data.copy(); revised.iloc[55] = [-.4, .1]
        second = r.backtest(revised, p)
        cutoff = str(data.index[54].date())
        cols = [col for col in first['decisions'] if col != 'Actual Execution Cost Fraction']
        a = first['decisions'].loc[first['decisions']['Decision Date'] <= cutoff, cols]
        b = second['decisions'].loc[second['decisions']['Decision Date'] <= cutoff, cols]
        pd.testing.assert_frame_equal(a, b)

    def test_new_allocation_cannot_collect_execution_day_asset_return(self):
        p = profile(); data = returns(); first = r.backtest(data, p)
        revised = data.copy(); revised.iloc[50] = [.5, -.5]
        second = r.backtest(revised, p)
        pd.testing.assert_frame_equal(first['curves'].loc[:data.index[50]], second['curves'].loc[:data.index[50]])

    def test_period_costs_and_daily_wealth_reconcile(self):
        p = profile(); result = r.backtest(returns(), p)
        for name, curve in result['curves'].groupby('Strategy'):
            periods = result['periods'].loc[result['periods'].Strategy == name, 'Net Return']
            expected = (1 + p.cash_daily_return) * np.prod(1 + periods)
            self.assertAlmostEqual(curve.Equity.iloc[-1], expected)
            self.assertAlmostEqual(np.prod(1 + curve.Return.iloc[1:]), curve.Equity.iloc[-1])

    def test_unused_future_tail_does_not_change_completed_periods(self):
        p = profile(); data = returns(79)
        first = r.backtest(data.iloc[:76], p); second = r.backtest(data, p)
        pd.testing.assert_frame_equal(first['curves'], second['curves'])
        pd.testing.assert_frame_equal(first['periods'], second['periods'])
        self.assertEqual(second['metadata']['unused_tail_sessions'], 3)

    def test_cash_matches_declared_rate_and_has_no_fees(self):
        p = profile(); result = r.backtest(returns(), p)
        cash = result['curves'].query('Strategy == "Cash"')
        self.assertAlmostEqual(cash.Equity.iloc[-1], (1 + p.cash_daily_return) ** (len(cash) - 1))
        self.assertEqual(cash['Fee Units'].sum(), 0)


class InputAndCLITests(unittest.TestCase):
    def test_currency_mismatch_and_duplicate_headers_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'returns.csv'; returns().to_csv(path, index_label='Date')
            with self.assertRaises(ValueError): r.load_returns(path, 'USD', profile())
            path.write_text('Date,A,A\n2020-01-01,.01,.02\n')
            with self.assertRaises(ValueError): r.load_returns(path, 'EUR', profile())

    def test_missing_and_impossible_returns_are_rejected(self):
        for value in [np.nan, np.inf, -1.]:
            data = returns(); data.iloc[0, 0] = value
            with self.subTest(value=value), self.assertRaises(ValueError): r.validate_returns(data)

    def test_cli_writes_explicit_research_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'profile.json'; path.write_text(json.dumps(asdict(profile())))
            output = Path(tmp) / 'result'
            with patch.object(r, 'demo_returns', return_value=returns()), contextlib.redirect_stdout(io.StringIO()):
                code = r.cli(['--profile', str(path), '--demo', '--output-dir', str(output)])
            self.assertEqual(code, 0)
            self.assertEqual(len(list(output.iterdir())), 8)
            meta = json.loads((output / 'portfolio_metadata.json').read_text())
            self.assertTrue(meta['synthetic_data'])
            self.assertFalse(meta['profile_personally_calibrated'])
            self.assertFalse(meta['independent_unseen_data_verified'])
            self.assertEqual(meta['research_version'], r.__version__)

    def test_versions_and_profiles_are_explicit(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as result:
            r.cli(['--version'])
        self.assertEqual(result.exception.code, 0)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit): r.cli(['--demo'])
