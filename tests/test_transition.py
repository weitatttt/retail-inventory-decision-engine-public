import sys, unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from verify_benchmark import step
class Transition(unittest.TestCase):
    def test_lead_time_and_cost(self):
        on,p1,p2=map(np.array,[[2],[1],[0]])
        for d,q,expected in [(4,5,(0,1,0,5,5)),(2,0,(0,2,5,0,10)),(2,0,(3,0,0,0,3))]:
            r=step(on,p1,p2,np.array([d]),np.array([q]))
            self.assertEqual(tuple(int(r[k][0]) for k in ['end','lost','p1','p2']),expected[:4]); self.assertEqual(int((r['holding_ticks']+r['shortage_ticks'])[0]),expected[4]); on,p1,p2=r['end'],r['p1'],r['p2']
    def test_zero_demand(self):
        r=step(*map(np.array,[[3],[2],[7],[0],[100]])); self.assertEqual(r['holding_ticks'][0],5); self.assertEqual(r['shortage_ticks'][0],0)
if __name__=='__main__': unittest.main()
