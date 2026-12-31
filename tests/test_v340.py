"""Behavioral and execution checks for the 3.4.0 model change."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from test_behavioral_trading import config, market, m


class CPTNormalizationTests(unittest.TestCase):
    def test_constant_mixed_distribution_is_not_forced_to_minus_one(self):
        x=pd.DataFrame({'RET':[.01,-.01]*100})
        score=m.cpt_series(x).dropna()
        self.assertTrue(((score>-1)&(score<0)).all())
        self.assertLess(float(score.std()),1e-12)

    def test_gain_and_loss_extremes_and_flat_market(self):
        for value,expected in [(.01,1.),(-.01,-1.),(0.,0.)]:
            with self.subTest(value=value):
                score=m.cpt_series(pd.DataFrame({'RET':[value]*150})).dropna()
                np.testing.assert_allclose(score,expected)

    def test_mixed_regimes_react_without_clipping(self):
        values=np.r_[np.tile([.03,-.005],80),np.tile([.005,-.03],80)]
        score=m.cpt_series(pd.DataFrame({'RET':values})).dropna()
        self.assertTrue(((score>-1)&(score<1)).all())
        self.assertGreater(score.iloc[0],0)
        self.assertLess(score.iloc[-1],0)

    def test_normalization_is_invariant_to_positive_return_scale(self):
        values=np.random.default_rng(42).normal(.001,.01,300)
        a=m.cpt_series(pd.DataFrame({'RET':values}))
        b=m.cpt_series(pd.DataFrame({'RET':values*5}))
        np.testing.assert_allclose(a,b,atol=1e-12,equal_nan=True)

    def test_future_returns_cannot_change_past_cpt_scores(self):
        x=m.indicators(market(100*np.exp(np.cumsum(np.random.default_rng(1).normal(0,.01,400)))))
        pd.testing.assert_frame_equal(m.cpt_indicators(x.iloc[:250]),m.cpt_indicators(x).iloc[:250])

    def test_today_return_is_included_and_tomorrow_is_not(self):
        x=pd.DataFrame({'RET':np.tile([.01,-.01],70)})
        baseline=m.cpt_series(x)
        changed=x.copy(); changed.loc[130,'RET']=.2
        revised=m.cpt_series(changed)
        pd.testing.assert_series_equal(baseline.iloc[:130],revised.iloc[:130])
        self.assertNotEqual(baseline.iloc[130],revised.iloc[130])

    def test_initial_window_is_unavailable_not_fake_neutral(self):
        x=m.indicators(market(np.arange(100,300)))
        frame=m.cpt_indicators(x)
        self.assertTrue(frame.CPT.iloc[:126].isna().all())
        self.assertFalse(frame.CPT_READY.iloc[:126].any())
        self.assertTrue(frame.CPT_READY.iloc[126:].all())

    def test_missing_return_requires_a_new_complete_window(self):
        x=pd.DataFrame({'RET':np.tile([.01,-.01],100)})
        x.loc[150,'RET']=np.nan
        score=m.cpt_series(x,window=20)
        self.assertTrue(score.iloc[150:170].isna().all())
        self.assertTrue(np.isfinite(score.iloc[170]))

    def test_raw_components_reconcile_with_value(self):
        values=np.tile([.02,-.01],70)
        frame=m.cpt_indicators(pd.DataFrame({'RET':values}))
        last=frame.iloc[-1]
        self.assertAlmostEqual(last.CPT_RAW,m.cpt_value(values[-126:]))
        self.assertAlmostEqual(last.CPT_RAW,last.CPT_GAIN_VALUE-last.CPT_LOSS_VALUE)
        self.assertAlmostEqual(last.CPT,last.CPT_RAW/(last.CPT_GAIN_VALUE+last.CPT_LOSS_VALUE))


class BacktestComparisonTests(unittest.TestCase):
    def test_common_period_follows_full_indicator_warmup(self):
        raw=market(100*np.exp(np.cumsum(np.random.default_rng(4).normal(0,.01,350))))
        analysis,evaluation=m.prepare_analysis(raw)
        self.assertEqual(evaluation.index[0],raw.index[199])
        self.assertEqual(len(evaluation),151)
        self.assertFalse(analysis.BACKTEST_READY.iloc[:199].any())
        self.assertTrue(evaluation.CPT_READY.all())
        curves=[m.backtest(evaluation,False),m.backtest(evaluation,True),m.buy_and_hold(evaluation)]
        for curve,metrics in curves:
            pd.testing.assert_index_equal(curve.index,evaluation.index)
            self.assertEqual(curve.Equity.iloc[0],1)
            self.assertEqual(curve.Position.iloc[0],0)
            self.assertEqual(metrics['Evaluated Sessions'],150)

    def test_prepared_cpt_keeps_its_history_at_evaluation_start(self):
        _,evaluation=m.prepare_analysis(market(np.linspace(100,200,350)))
        curve,_=m.backtest(evaluation,True)
        self.assertTrue(curve.Score.notna().all())
        expected=.65*evaluation.apply(m.tech_score,axis=1)+.35*evaluation.CPT
        np.testing.assert_allclose(curve.Score,expected)

    def test_buy_and_hold_costs_and_execution_match_an_always_long_strategy(self):
        x=market([100,110,120]); x['Open']=[100,90,100]
        with patch.object(m,'tech_score',new=lambda row:1.):
            strategy,_=m.backtest(x,False,dd_limit=.99,cost_bps=10)
        benchmark,metrics=m.buy_and_hold(x,cost_bps=10)
        pd.testing.assert_frame_equal(strategy.drop(columns='Score'),benchmark)
        self.assertAlmostEqual(benchmark.Equity.iloc[-1],(120/90)*.999)
        self.assertEqual(metrics['Exposure'],1)
        self.assertEqual(metrics['Entries'],1)
        self.assertEqual(metrics['Exits'],0)
        self.assertEqual(metrics['Completed Trades'],0)
        self.assertTrue(metrics['Open Position'])

    def test_buy_and_hold_has_no_drawdown_shutdown(self):
        benchmark,metrics=m.buy_and_hold(market([100,100,50,40]),cost_bps=0)
        np.testing.assert_array_equal(benchmark.Position,[0,1,1,1])
        self.assertAlmostEqual(metrics['Max Drawdown'],-.6)
        self.assertIsNone(metrics['Drawdown Stop Trigger'])

    def test_shutdown_dates_counts_and_retained_loss(self):
        x=market([100,100,60,30,200])
        with patch.object(m,'tech_score',new=lambda row:1.):
            curve,metrics=m.backtest(x,False,cost_bps=100)
        self.assertEqual(metrics['Drawdown Stop Trigger'],x.index[2].date().isoformat())
        self.assertEqual(metrics['Drawdown Stop Exit'],x.index[3].date().isoformat())
        self.assertEqual(metrics['Entries'],1)
        self.assertEqual(metrics['Exits'],1)
        self.assertEqual(metrics['Completed Trades'],1)
        self.assertFalse(metrics['Open Position'])
        np.testing.assert_array_equal(curve['Drawdown Stopped'],[False,False,True,True,True])
        self.assertAlmostEqual(curve.Equity.iloc[-1],.99*.6*.5*.99)

    def test_final_session_breach_does_not_invent_an_exit(self):
        x=market([100,100,60])
        with patch.object(m,'tech_score',new=lambda row:1.):
            _,metrics=m.backtest(x,False,cost_bps=0)
        self.assertTrue(metrics['Open Position'])
        self.assertIsNone(metrics['Drawdown Stop Exit'])
        self.assertIn('kein späterer Ausstieg verfügbar',' '.join(m.backtest_summary('Test',metrics)))

    def test_actual_round_trips_are_counted(self):
        x=market([100]*6)
        _,metrics=m.simulate_positions(x,[0,1,0,1,1,0],dd_limit=.25,cost_bps=0)
        self.assertEqual(metrics['Entries'],2)
        self.assertEqual(metrics['Exits'],2)
        self.assertEqual(metrics['Completed Trades'],2)
        self.assertAlmostEqual(metrics['Exposure'],3/5)

    def test_risk_estimates_exclude_the_starting_capital_anchor(self):
        _,metrics=m.buy_and_hold(market([100,110,99]),cost_bps=0)
        returns=pd.Series([0.,-.1])
        self.assertAlmostEqual(metrics['Annual Volatility'],returns.std()*np.sqrt(252))
        self.assertAlmostEqual(metrics['Sharpe rf=0'],returns.mean()/returns.std()*np.sqrt(252))

    def test_one_evaluated_session_does_not_invent_risk_estimates(self):
        _,metrics=m.buy_and_hold(market([100,110]),cost_bps=0)
        self.assertIsNone(metrics['Annual Volatility'])
        self.assertIsNone(metrics['Sharpe rf=0'])
        self.assertIn('nicht schätzbar',' '.join(m.backtest_summary('Test',metrics,benchmark=True)))


class ReportingTests(unittest.TestCase):
    def test_missing_fundamental_rows_and_coverage_are_explicit(self):
        class FakeTicker:
            def get_info(self): return {'forwardPE':23.1}
            quarterly_income_stmt=pd.DataFrame([[12,11,10,9,8]],index=['Net Income'])
            quarterly_cashflow=pd.DataFrame([[30],[-10]],index=['Operating Cash Flow','Capital Expenditure'])
        with patch.object(m.yf,'Ticker',return_value=FakeTicker()):
            facts,score,notes=m.fundamentals('TEST')
        self.assertFalse(facts['revenue_yoy_available'])
        self.assertEqual(facts['coverage_available'],3)
        self.assertEqual(facts['coverage_total'],4)
        self.assertAlmostEqual(score,.55)
        self.assertTrue(any('Umsatz:' in note and 'fehlt' in note for note in notes))

    def test_unavailable_fundamentals_are_not_claimed_complete(self):
        class FakeTicker:
            def get_info(self): raise RuntimeError('Unavailable')
            quarterly_income_stmt=pd.DataFrame()
            quarterly_cashflow=pd.DataFrame()
        with patch.object(m.yf,'Ticker',return_value=FakeTicker()):
            facts,score,notes=m.fundamentals('TEST')
        self.assertEqual(facts['coverage_available'],0)
        self.assertEqual(score,0)
        self.assertIn('0/4',' '.join(notes))

    def test_report_and_metadata_distinguish_snapshot_and_comparison(self):
        raw=market(100*np.exp(np.cumsum(np.random.default_rng(2).normal(0,.01,350))))
        with tempfile.TemporaryDirectory() as tmp:
            cfg=config(output_dir=tmp,include_fundamentals=False,mc_paths=10,mc_days=5)
            with patch.object(m.yf,'download',return_value=raw), contextlib.redirect_stdout(io.StringIO()):
                m.main(cfg)
            report=(Path(tmp)/'test_signal_report.txt').read_text()
            meta=json.loads((Path(tmp)/'test_run_metadata.json').read_text())
            comparison=pd.read_csv(Path(tmp)/'test_backtest_comparison.csv',index_col=0)
            analysis=pd.read_csv(Path(tmp)/'test_market_analysis.csv',index_col=0)
            self.assertIn('Snapshot-Hybridscore (nicht historisch validiert)',report)
            self.assertIn('Kaufen und Halten',report)
            self.assertIn('Investitionsquote',report)
            self.assertFalse(meta['snapshot_hybrid_historically_validated'])
            self.assertEqual(meta['warmup_rows'],199)
            self.assertEqual(len(comparison),3)
            self.assertEqual(comparison['Backtest Start'].nunique(),1)
            self.assertEqual(comparison['Backtest End'].nunique(),1)
            self.assertEqual(meta['cpt_normalization'],'weighted_gain_loss_balance')
            self.assertTrue(analysis.SNAPSHOT_HYBRID.iloc[:-1].isna().all())
            self.assertTrue(np.isfinite(analysis.SNAPSHOT_HYBRID.iloc[-1]))
            self.assertNotIn('HYBRID',analysis.columns)
