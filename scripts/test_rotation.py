import json
import sys
import unittest
from leader_rotation import snapshot,performance,MARKETS,ROOT

class Rotation(unittest.TestCase):
    def test_snapshot(self):
        data=json.loads((ROOT/'kr_rotation.json').read_text())
        if '--aligned' in sys.argv:
            self.assertEqual(data['date'],json.loads((ROOT/'kr_flow.json').read_text())['date'])
            self.assertEqual(data['date'],max(json.loads((ROOT/'krx_indices.json').read_text())))
        for m in MARKETS:
            rows=data[m]['history']
            self.assertEqual(len(rows),20)
            self.assertEqual(sorted(rows)[-6],data['base'])
            self.assertEqual(max(rows),data['date'])
            current=rows[data['date']]
            members=data[m]['members']
            self.assertEqual(len({x['code'] for x in members}),len(members))
            self.assertEqual(sum(x['old'] for x in members),20)
            self.assertEqual(sum(x['now'] for x in members),20)
            self.assertEqual(len(members)-20,current['entered'])
            self.assertEqual(sum(x['candidate'] for x in members),current['qualified'])
            self.assertEqual(sum(x['old'] and x['beat'] for x in members),current['wins'])
            for r in rows.values():
                self.assertTrue(0<=r['qualified']<=r['entered']<=20)
                self.assertTrue(0<=r['wins']<=r['valid']<=20)
                self.assertTrue(16<=r['valid'] and r['covered']<=r['valid'])
            for x in members:
                if x['candidate']:
                    self.assertTrue(x['now'] and not x['old'] and x['beat'] and min(x['turn'],x['r5'],x['rs'])>=0)

    def test_switch(self):
        bars=[]
        for i in range(26):
            day={}
            for j in range(100):
                h=min(i,20) if j<20 else 10*max(i-20,0) if j<40 else 0
                c=100+h
                day[str(j)]=[c,c,c,c-bars[-1][str(j)][2] if bars else 0,c,200 if 20<=j<40 and i>20 else 100]
            bars.append(day)
        r=snapshot(bars,[100]*26,25)
        self.assertEqual([r['wins'],r['qualified'],r['entered']],[0,20,20])
        self.assertAlmostEqual(r['old_pp'],-3.3333)
        self.assertAlmostEqual(r['new_pp'],13.3333)
        self.assertEqual(r,snapshot(bars+[{}],[100]*26+[50],25))
        for day in bars[-5:]:
            day['20'][5]=100
        self.assertEqual(snapshot(bars,[100]*26,25)['qualified'],19)
        bars[-1]['21'][3]=0
        self.assertIsNone(performance(bars,'21',25,5))
        del bars[-1]['0']
        self.assertEqual(snapshot(bars,[100]*26,25)['valid'],19)
        with self.assertRaises(ValueError):snapshot(bars,[100]*26,24)

if __name__=='__main__':
    unittest.main(argv=[sys.argv[0]])
