"""Chronology, frozen-rule replay and honest research status."""
import contextlib
from datetime import datetime,time,timezone
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from test_behavioral_trading import config,market,m
import behavioral_validation as v


def prices(count=1000):
    return market(100*np.exp(np.cumsum(np.random.default_rng(42).normal(.0002,.01,count))))


class ChronologyTests(unittest.TestCase):
    def test_return_intervals_are_disjoint_and_holdout_is_last(self):
        index=pd.bdate_range('2020-01-01',periods=1001)
        splits=v.chronological_splits(index)
        self.assertEqual(len(splits),4)
        self.assertEqual(splits[-1],{'phase':'holdout','fold':0,'anchor':748,'end':1000})
        observed=[]
        for split in splits:
            observed.extend(range(split['anchor']+1,split['end']+1))
        self.assertEqual(len(observed),len(set(observed)))
        self.assertGreaterEqual(splits[0]['anchor'],252)
        self.assertEqual(splits[-2]['end'],splits[-1]['anchor'])

    def test_insufficient_history_is_rejected_without_shortening_holdout(self):
        with self.assertRaisesRegex(ValueError,'mindestens 756'):
            v.chronological_splits(pd.bdate_range('2020-01-01',periods=756))

    def test_invalid_window_and_unsorted_index_are_rejected(self):
        index=pd.bdate_range('2020-01-01',periods=1001)
        for kwargs in [{'holdout':0},{'fold':1.5},{'min_history':True}]:
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                v.chronological_splits(index,**kwargs)
        with self.assertRaises(ValueError): v.chronological_splits(index[::-1])

    def test_temporal_results_never_claim_independent_unseen_data(self):
        _,evaluation=m.prepare_analysis(prices())
        result=v.temporal_validation(evaluation,config(),m.backtest,m.buy_and_hold,m.__version__)
        self.assertFalse(result['metadata']['independent_unseen_data_verified'])
        self.assertFalse(result['metadata']['parameter_fitting'])
        self.assertIn('Retrospektive Analyse',' '.join(result['report']))
        self.assertEqual(result['periods'].groupby(['Phase','Fold']).size().tolist(),[3,3,3])
        self.assertTrue((result['periods']['History End']<result['periods']['First Evaluation Session']).all())
        self.assertEqual(result['periods'].query('Phase == "holdout"')['Evaluated Sessions'].tolist(),[252]*3)

    def test_holdout_changes_cannot_change_earlier_fold_results(self):
        raw=prices()
        _,evaluation=m.prepare_analysis(raw)
        first=v.temporal_validation(evaluation,config(),m.backtest,m.buy_and_hold,m.__version__)
        start=v.chronological_splits(evaluation.index)[-1]['anchor']
        date=evaluation.index[start+1]
        modified=raw.copy(); modified.loc[date:,['Open','High','Low','Close']]*=np.linspace(.5,2,len(raw.loc[date:]))[:,None]
        _,changed=m.prepare_analysis(modified)
        second=v.temporal_validation(changed,config(),m.backtest,m.buy_and_hold,m.__version__)
        a=first['periods'].query('Phase == "walk_forward"')
        b=second['periods'].query('Phase == "walk_forward"')
        pd.testing.assert_frame_equal(a,b)
        pd.testing.assert_frame_equal(first['curves'].query('Phase == "walk_forward"'),second['curves'].query('Phase == "walk_forward"'))

    def test_each_segment_starts_flat_and_does_not_inherit_shutdown(self):
        _,evaluation=m.prepare_analysis(prices())
        result=v.temporal_validation(evaluation,config(),m.backtest,m.buy_and_hold,m.__version__)
        for _,curve in result['curves'].groupby(['Phase','Fold','Strategy']):
            self.assertEqual(curve.Position.iloc[0],0)
            self.assertEqual(curve.Equity.iloc[0],1)
            self.assertFalse(curve['Drawdown Stopped'].iloc[0])
        benchmark=result['periods'].query('Strategy == "Buy and Hold"')
        np.testing.assert_allclose(benchmark['Excess Return vs Buy and Hold'],0)

    def test_validation_main_writes_extra_auditable_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg=config(validate=True,include_fundamentals=False,output_dir=tmp,mc_paths=10,mc_days=5)
            with patch.object(m.yf,'download',return_value=prices()),contextlib.redirect_stdout(io.StringIO()):
                m.main(cfg)
            self.assertEqual(len(list(Path(tmp).iterdir())),16)
            meta=json.loads((Path(tmp)/'test_validation_metadata.json').read_text())
            self.assertEqual(meta['assessment'],'retrospective_chronological_check')
            self.assertFalse(meta['independent_unseen_data_verified'])
            self.assertTrue((Path(tmp)/'test_validation_curves.csv').stat().st_size>0)

    def test_short_validation_fails_before_fundamental_network_calls(self):
        with patch.object(m.yf,'download',return_value=prices(800)), \
             patch.object(m.yf,'Ticker',side_effect=AssertionError('Must not fetch fundamentals')):
            with self.assertRaises(ValueError): m.main(config(validate=True))

    def test_new_config_options_and_mutual_exclusion(self):
        cfg=m.parse_config(['--ticker','TEST','--validate','--holdout-sessions','126','--fold-sessions','63'])
        self.assertTrue(cfg.validate); self.assertEqual(cfg.holdout_sessions,126)
        for kwargs in [{'validate':True,'freeze_validation':True},{'holdout_sessions':1},
                       {'evaluate_validation':''},{'freeze_validation':True,'evaluate_validation':'plan.json'}]:
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError): config(**kwargs)


class FrozenProtocolTests(unittest.TestCase):
    def setUp(self):
        self.raw=prices(700)
        self.cfg=config(holdout_sessions=20)
        self.now=datetime.combine(self.raw.index[450].date(),time(12),tzinfo=timezone.utc)
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'protocol.json'
        v.freeze_protocol(self.raw.iloc[:450],self.cfg,self.path,m.__version__,now=self.now)

    def evaluate(self,incoming=None,cfg=None,version=None,prepare=None):
        return v.evaluate_protocol(self.path,self.raw if incoming is None else incoming,cfg or self.cfg,
                                   version or m.__version__,prepare or m.prepare_analysis,m.backtest,m.buy_and_hold)

    def test_freezing_does_not_overwrite_existing_protocol(self):
        before=self.path.read_bytes()
        with self.assertRaises(ValueError):
            v.freeze_protocol(self.raw.iloc[:450],self.cfg,self.path,m.__version__,now=self.now)
        self.assertEqual(self.path.read_bytes(),before)

    def test_today_candle_is_not_frozen(self):
        other=Path(self.temp.name)/'today.json'
        v.freeze_protocol(self.raw.iloc[:451],self.cfg,other,m.__version__,now=self.now)
        plan=json.loads(other.read_text())
        self.assertEqual(plan['frozen_last_session'],str(self.raw.index[449].date()))
        self.assertFalse(plan['independent_registration_verified'])

    def test_pending_horizon_hides_all_performance(self):
        with patch.object(m,'prepare_analysis',side_effect=AssertionError('No performance before full horizon')):
            result=self.evaluate(incoming=self.raw.iloc[:460],prepare=m.prepare_analysis)
        self.assertEqual(result['metadata']['status'],'pending')
        self.assertEqual(result['metadata']['observed_sessions'],9)
        self.assertNotIn('backtests',result['metadata'])
        self.assertIsNone(result['curves'])

    def test_complete_replay_uses_exact_frozen_horizon(self):
        result=self.evaluate()
        self.assertEqual(result['metadata']['status'],'complete')
        self.assertEqual(result['metadata']['evaluation_start'],str(self.raw.index[451].date()))
        self.assertEqual(result['metadata']['evaluation_end'],str(self.raw.index[470].date()))
        for _,curve in result['curves'].groupby('Strategy'):
            self.assertEqual(len(curve),21)
            self.assertEqual(curve.index[0],self.raw.index[450])
            self.assertEqual(curve.index[-1],self.raw.index[470])
        self.assertFalse(result['metadata']['independent_registration_verified'])

    def test_later_data_cannot_change_fixed_horizon_results(self):
        first=self.evaluate()
        revised=self.raw.copy(); revised.loc[self.raw.index[471]:,['Open','High','Low','Close']]*=3
        second=self.evaluate(incoming=revised)
        self.assertEqual(first['metadata']['backtests'],second['metadata']['backtests'])
        pd.testing.assert_frame_equal(first['curves'],second['curves'])

    def test_fitting_context_never_receives_later_data(self):
        seen=[]
        def prepare(frame):
            seen.append(frame.index[-1]); return m.prepare_analysis(frame)
        self.evaluate(prepare=prepare)
        self.assertEqual(seen,[self.raw.index[470]])

    def test_different_rules_or_source_or_version_are_rejected(self):
        with self.assertRaises(ValueError): self.evaluate(cfg=config(holdout_sessions=20,transaction_cost_bps=20))
        with self.assertRaises(ValueError): self.evaluate(version='99.0.0')
        with patch.object(v,'_source_hashes',return_value={'changed':True}):
            with self.assertRaises(ValueError): self.evaluate()

    def test_revised_historical_prices_fail_closed(self):
        revised=self.raw.copy(); revised.iloc[449,revised.columns.get_loc('Close')]+=.01
        with self.assertRaisesRegex(ValueError,'revidiert'): self.evaluate(incoming=revised)
        with self.assertRaisesRegex(ValueError,'Stichtag'): self.evaluate(incoming=self.raw.iloc[450:])

    def test_corrupted_plan_or_history_is_rejected(self):
        original=self.path.read_text(); plan=json.loads(original)
        plan['evaluation_sessions']=21; self.path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError,'beschädigt'): self.evaluate()
        self.path.write_text(original)
        history=self.path.parent/json.loads(original)['history_file']
        history.write_bytes(history.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError,'Kurshistorie'): self.evaluate()

    def test_path_traversal_in_plan_is_rejected(self):
        plan=json.loads(self.path.read_text()); plan['history_file']='../unexpected.csv'
        plan['protocol_sha256']=v._digest({key:value for key,value in plan.items() if key!='protocol_sha256'})
        self.path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError,'Historienpfad'): self.evaluate()

    def test_replay_horizon_cannot_be_extended_by_cli_settings(self):
        result=self.evaluate(cfg=config(holdout_sessions=100))
        self.assertEqual(result['metadata']['required_sessions'],20)
        self.assertEqual(result['metadata']['evaluation_end'],str(self.raw.index[470].date()))

    def test_freeze_and_replay_main_do_not_fetch_fundamentals_or_email(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(m.yf,'download',return_value=self.raw.iloc[:450]), \
                 patch.object(m,'fundamentals',side_effect=AssertionError('No snapshot needed')), \
                 patch.object(m,'email_report',side_effect=AssertionError('No email')), \
                 contextlib.redirect_stdout(io.StringIO()):
                m.main(config(freeze_validation=True,output_dir=tmp,holdout_sessions=20))
            self.assertEqual(len(list(Path(tmp).iterdir())),2)
            plan=Path(tmp)/'test_validation_protocol.json'
            with patch.object(m.yf,'download',return_value=self.raw.iloc[:450]), \
                 patch.object(m,'fundamentals',side_effect=AssertionError('No snapshot needed')), \
                 contextlib.redirect_stdout(io.StringIO()) as output:
                m.main(config(evaluate_validation=str(plan),output_dir=tmp))
            self.assertIn('noch nicht vollständig',output.getvalue())
