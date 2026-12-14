import json
from datetime import date
from pathlib import Path
import unittest,sys
sys.path.insert(0,str(Path.cwd()))
from scripts.defense import limits,stress,replay,cash_floor
from defense_history import change


class Account(unittest.TestCase):
    def test_scenarios(self):
        lim=limits(900,1000,10,15)
        self.assertAlmostEqual(lim['budget'],50)
        for peak in (1000,1100):
            self.assertEqual(limits(850,peak,3,15)['budget'],0)
        self.assertEqual(limits(850,0,3,15)['budget'],25.5)
        with self.assertRaises(ValueError):
            limits(1000,900,5,10)
        s=stress({'A':.4,'B':.3,'CASH':.3},['A'],900,100,5,10,10,50)
        self.assertAlmostEqual(s['opening'],55)
        self.assertAlmostEqual(s['extra'],64.5)
        self.assertAlmostEqual(s['net'],780.5)
        self.assertAlmostEqual(s['rows'][0]['loss'],76)
        self.assertEqual(stress({'CASH':1},[],900,0,10,10,10,50)['loss'],0)
        self.assertLess(stress({'A':1},[],100,900,25,0,0,20)['net'],0)
        with self.assertRaises(ValueError):
            stress({'A':.4},[],900,0,10,10,10,50)

    def test_cash(self):
        self.assertIsNone(cash_floor(100,1,0,1))
        self.assertIsNone(cash_floor(100,0,0,1))
        self.assertIsNone(cash_floor(100,0,20,0))
        self.assertEqual(cash_floor(100,.6,4,5)['target'],.6)
        self.assertEqual(cash_floor(100,.2,8,5)['target'],.5)
        self.assertEqual(cash_floor(1000,0,69,30)['target'],.566)
        for current in [0,.1,.201,.66,.999]:
            for shock in [1,5,17,40,100]:
                for limit in [.01,.5,3,20,100]:
                    loss=(1-current)*shock
                    p=cash_floor(100,current,loss,limit)
                    self.assertLessEqual(p['after'],limit+1e-8)
                    self.assertTrue(current<=p['target']<=1)
                    self.assertAlmostEqual(p['after'],(1-p['target'])*shock)
                    if p['floor']>0:
                        self.assertGreater((1-p['floor']+.001)*shock,limit-1e-9)

    def test_paths(self):
        self.assertEqual(change([0,0,100],[120,80,110,10,90]),[-100000,100000])
        self.assertIsNone(change([0,0,100],[120,80,110,9,90]))
        ds=json.loads(Path('data/kr_defense.json').read_text())
        cal=json.loads(Path('data/krx_indices.json').read_text())
        d=date.fromisoformat(ds['date'])
        cal={k:v for k,v in cal.items() if k<=ds['date']}
        w={'005930.KS':.6,'000660.KS':.3,'CASH':.1}
        first,v=replay(ds,cal,w,d)
        self.assertLess(first,v[0][0])
        self.assertEqual(v[-1][0],ds['date'])
        with self.assertRaises(ValueError):
            replay(ds,cal,{'005930.KQ':1},d)
        ds['history'][v[-6][0]].pop('000660')
        self.assertEqual(len(replay(ds,cal,w,d)[1]),5)
        ds['history'][v[-1][0]].pop('005930')
        with self.assertRaises(ValueError):
            replay(ds,cal,w,d)


if __name__=='__main__':
    unittest.main()
