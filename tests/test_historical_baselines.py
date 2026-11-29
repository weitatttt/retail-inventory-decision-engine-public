import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import historical_baselines as h
import numpy as np
import pandas as pd

class TestHistorical(unittest.TestCase):
    def test_transition(self):
        state=tuple(np.array([a]) for a in [2,1,0]); costs=[]
        for d,q in [(4,5),(2,0),(2,0)]:
            state,served,lost=h.step(state,np.array([d]),np.array([q]));costs.append(int(state[0][0]+5*lost[0]))
        self.assertEqual(costs,[5,10,3]);self.assertEqual(state[0][0],3)
    def test_fractional_target(self):
        dates=pd.date_range('2022-01-03',periods=60,freq='W-MON'); x=np.full((1,60),4);f=np.ones_like(x,bool)
        q=h.order(x,f,dates,tuple(np.array([a]) for a in [2,3,1]),h.Policy('raw_mean',13,2.5))
        self.assertEqual(q.tolist(),[4])
    def test_mask_and_causal_proxy(self):
        x=np.array([[2,4,0,100]]); f=np.array([[True,True,False,True]])
        self.assertEqual(h.reconstruct(x,f).tolist(),[[2,4,3,100]])
        self.assertEqual(h.reconstruct(x[:,:3],f[:,:3]).tolist(),[[2,4,3]])
    def test_future_invariance(self):
        dates=pd.date_range('2021-04-12',periods=85,freq='W-MON'); rng=np.random.default_rng(42); x=rng.poisson(2,(3,85));f=x>0
        for method in ['raw_mean','masked_mean','seasonal_masked','seasonal_naive']:
            p=h.Policy(method,52 if method=='seasonal_naive' else 13,3)
            self.assertEqual(h.invariance(x,f,dates,69,p,h.Policy('raw_mean',13,3)),6)
    def test_zero_series_and_zero_demand(self):
        dates=pd.date_range('2021-04-12',periods=85,freq='W-MON'); x=np.zeros((2,85),dtype=int); f=np.zeros_like(x,bool)
        p=h.Policy('seasonal_masked',13,4)
        m,q=h.episode(x,f,dates,x,69,p,h.Policy('raw_mean',13,3))
        self.assertEqual(m['cost_ticks'],0); self.assertIsNone(m['fill_rate']);self.assertEqual(q.shape,(6,2))
