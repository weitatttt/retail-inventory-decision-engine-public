import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import numpy as np
import pandas as pd
import final_replay as r
class TestFinal(unittest.TestCase):
    def test_adapter(self):
        dates=pd.date_range('2021-04-12',periods=157,freq='W-MON').strftime('%Y-%m-%d');idx=pd.MultiIndex.from_tuples([(1,1),(1,2)],names=r.b.KEY)
        sales=pd.DataFrame(4,index=idx,columns=dates);flags=sales>0
        st=pd.DataFrame({r.v.END:[0,10],r.v.P1:[0,0],r.v.P2:[0,0]},index=idx)
        q,bank=r.adapter(sales,flags,st,r.a.Candidate('point_arrival','seasonal_masked',13,1.5),52)
        np.testing.assert_array_equal(q,[6,4]);self.assertEqual(bank.x.shape,(2,157))
    def test_prefix_alignment(self):
        s=pd.DataFrame([[1,2]],columns=['2024-04-01','2024-04-08']);f=(s>0).iloc[:,::-1]
        with self.assertRaises(ValueError):r.prefix_bank(s,f,52)
    def test_arrival_cost(self):
        net=np.array([[-2,0,3]]);q=np.array([1]);diff=net-q[:,None]
        self.assertAlmostEqual(np.mean(np.maximum(diff,0)+.2*np.maximum(-diff,0)),(0.6+0.2+2)/3)
if __name__=='__main__':unittest.main()
