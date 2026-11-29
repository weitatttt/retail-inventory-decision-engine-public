import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import numpy as np
import pandas as pd
import robustness_freeze as r
import arrival_policies as a
import historical_baselines as b
class TestRobustness(unittest.TestCase):
    def setUp(self):
        rng=np.random.default_rng(5);x=rng.poisson(3,(8,90));f=np.ones_like(x,dtype=bool);self.bank=a.ForecastBank(x,f,pd.date_range('2021-04-12',periods=90,freq='W-MON'));self.warm=b.Policy('raw_mean',13,3)
    def test_two_week_regression(self):
        for p in [a.Candidate('coverage','seasonal_masked',13,3),a.Candidate('point_arrival','seasonal_masked',13,1.5),a.Candidate('net_quantile','seasonal_masked',13,.75)]:
            raw,q=r.episode(self.bank,self.bank.x,70,p,self.warm);m,qq=a.run_episode(self.bank,self.bank.x,70,p,self.warm);np.testing.assert_array_equal(q,qq);self.assertTrue(all(r.metrics(raw.sum(0))[k]==m[k] for k in r.KEYS))
    def test_other_leads(self):
        for lead in (1,3):
            raw,q=r.episode(self.bank,self.bank.x,70,a.Candidate('point_arrival','seasonal_masked',13,1.5),self.warm,lead=lead);self.assertEqual(len(q),8-lead);self.assertTrue((raw>=0).all());r.metrics(raw.sum(0))
    def test_group_additivity(self):
        a1=r.metrics([10,3,8,5,4]);a2=r.metrics([2,0,2,2,2]);total=r.metrics([12,3,10,7,6]);self.assertTrue(all(a1[k]+a2[k]==total[k] for k in r.KEYS))
if __name__=='__main__':unittest.main()
