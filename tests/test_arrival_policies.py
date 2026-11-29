import unittest,sys
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import arrival_policies as a
class ArrivalTests(unittest.TestCase):
    def test_lost_sales_not_backorders(self):
        state=tuple(np.array([v]) for v in (0,0,10))
        np.testing.assert_array_equal(a.projected_stock(state,np.array([7]),np.array([2])),[8])
    def test_exact_quantile_minimizer(self):
        net=np.array([[-2,0,1,2,7,10],[0,0,0,0,1,3]])
        q=np.maximum(a.discrete_quantile(net,5/6),0)
        for z,chosen in zip(net,q):
            cost=lambda k: np.maximum(k-z,0).sum()+5*np.maximum(z-k,0).sum()
            self.assertEqual(cost(chosen),min(cost(k) for k in range(15)))
    def test_chronology(self):
        rng=np.random.default_rng(17);x=rng.poisson(2,(5,100));f=np.ones_like(x,bool);dates=pd.date_range('2021-04-12',periods=100,freq='W-MON');t=70
        bank=a.ForecastBank(x,f,dates);xx=x.copy();xx[:,t:]+=99;ff=f.copy();ff[:,t:]=False
        alt=a.ForecastBank(xx,ff,dates)
        for m,w in [('seasonal_masked',13),('masked_mean',26)]:
            np.testing.assert_array_equal(bank.paths(t,m,w),alt.paths(t,m,w))
            self.assertEqual(bank.paths(t,m,w).shape,(5,42,3))
            self.assertTrue((bank.paths(t,m,w)>=0).all())
    def test_coverage_regression(self):
        rng=np.random.default_rng(22);x=rng.poisson(2,(8,100));f=x>0;dates=pd.date_range('2021-04-12',periods=100,freq='W-MON');warm=a.b.Policy('raw_mean',13,3);p=a.b.Policy('seasonal_masked',13,3)
        expected=a.b.episode(x,f,dates,x,75,p,warm);actual=a.run_episode(a.ForecastBank(x,f,dates),x,75,a.Candidate('coverage','seasonal_masked',13,3),warm)
        self.assertEqual(expected[0],actual[0]);np.testing.assert_array_equal(expected[1],actual[1])
if __name__=='__main__':unittest.main()
