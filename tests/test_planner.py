import sys, unittest, csv, io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import build_planner as p

def sample():
    rows=[];orders=[]
    for k in range(1,7):
        r=dict(Store='1',Product='2',Round=str(k),**{'Decision Date':p.DATES[k-1],'Arrival Date':p.ARRIVALS[k-1]})
        r.update({c:'0' for c in p.COLS});r.update({'End Inventory':'2','In Transit W+1':'1','Forecast W+1':'2','Forecast W+2':'1','Forecast W+3':'4','Projected Before Arrival':'0','Target Arrival Stock':'6','Orders':'6','Recommended Orders':'6','Arrival Demand P90':'8','Arrival Demand P50':'4'})
        rows.append(r);orders.append('Store,Product,Orders\n1,2,6\n')
    return rows,orders
class PlannerTests(unittest.TestCase):
    def test_rounds_and_export(self):
        r,o=sample();rounds=p.load_rounds(r,o,1);self.assertEqual(len(rounds),6);self.assertEqual(rounds[0]['csv'],o[0]);self.assertEqual(rounds[-1]['arrival'],'2024-06-03')
    def test_wrong_order(self):
        r,o=sample();o[0]=o[0].replace(',6',',7');self.assertRaises(ValueError,p.load_rounds,r,o,1)
    def test_wrong_inventory(self):
        r,o=sample();r[0]['Projected Before Arrival']='1';self.assertRaises(ValueError,p.load_rounds,r,o,1)
    def test_escape(self):
        self.assertNotIn('</script>',p.render({'x':'</script>'},'/*__PAYLOAD__*/'))
if __name__=='__main__':unittest.main()
