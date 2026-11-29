import sys
from pathlib import Path
import tempfile
import unittest
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import audit

class AuditTests(unittest.TestCase):
    def test_public_fixture(self):
        r=audit.fixture(); self.assertEqual(r['scored_cost_eur'],12.8); self.assertEqual(r['unscored_cost_eur'],1.4)
    def test_bad_archive_paths(self):
        for path in ('../escape','/absolute','C:/abs','a/../../b','a\\..\\b','CON.txt','a/evil.','a/file:stream'):
            with self.subTest(path=path), tempfile.TemporaryDirectory() as d:
                p=Path(d)/'test.zip'
                with zipfile.ZipFile(p,'w') as z: z.writestr(path,'x')
                with zipfile.ZipFile(p) as z:
                    with self.assertRaises(ValueError): audit.safe_members(z)
    def test_end_to_end_synthetic(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); p=root/'test.zip'
            with zipfile.ZipFile(p,'w') as z:
                z.writestr('VN2/Week 0 - Sales.csv','Store,Product,2024-04-01,2024-04-08\n1,2,0,4\n1,3,2,0\n')
                z.writestr('VN2/Week 0 - In Stock.csv','Store,Product,2024-04-01,2024-04-08\n1,3,1,0\n1,2,0,1\n')
                z.writestr('VN2/Week 0 - Initial State.csv','Store,Product,On hand,In transit\n1,2,2,4\n1,3,0,5\n')
                z.writestr('VN2/Week 0 - Master.csv','Store,Product,Category\n1,2,A\n1,3,B\n')
                for i in range(1,9): z.writestr(f'VN2/Week {i} - Sales.csv','Store,Product,Demand\n1,2,123456789\n1,3,0\n')
                for name in ('vn2_play.py','vn2_simulate.py','vn2_benchmark.py'): z.writestr('VN2/'+name,'raise RuntimeError("do not execute")')
                z.writestr('VN2/README.md','Synthetic fixture; not source data')
            r=audit.audit(p,root)
            self.assertEqual(r['checks']['missing_expected_roles'],[])
            self.assertEqual(r['tables']['sales0']['sales_cells']['zero'],2)
            self.assertEqual(r['stock_flag_sales_cross_tab']['0']['sales_zero'],2)
            self.assertFalse(r['tables']['flags0']['key_order_matches_sales0'])
            self.assertTrue(r['tables']['flags0']['key_set_matches_sales0'])
            self.assertFalse(r['checks']['published_dimensions_match']['series'])
            self.assertNotIn('123456789',str(r))
            private=root/'data'/'private'/r['archive_sha256']
            self.assertEqual(audit.sha(private/'original.zip'),audit.sha(p))
            self.assertTrue((private/'sealed_evaluation/VN2/Week 1 - Sales.csv').exists())
            self.assertFalse((private/'historical/VN2/Week 1 - Sales.csv').exists())
            self.assertEqual(audit.audit(p,root)['archive_sha256'],r['archive_sha256'])
    def test_duplicate_key_and_missing(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.csv'; p.write_text('Store,Product,2024-04-01\n1,2,\n1,2,0\n')
            r,*_=audit.read_table(p,'sales0'); self.assertEqual(r['duplicate_keys'],1); self.assertEqual(r['missing_cells'],1)

if __name__=='__main__': unittest.main()
