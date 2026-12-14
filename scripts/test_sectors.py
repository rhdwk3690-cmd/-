import json
import unittest
from datetime import date
from sector_metrics import load_series,compare,members,MODES,BASKETS,EOK
from sector_data import ROOT,collect


class Sectors(unittest.TestCase):
    def test_math(self):
        days={'a':{'시장':200,'A':80,'B':30},'b':{'시장':100,'A':40,'B':20},
              'c':{'시장':150,'A':80,'B':10},'d':{'시장':450,'A':100,'B':120}}
        s=compare(days,1)
        by={r['업종']:r for r in s['rows']}
        self.assertEqual(by['A']['구분'],'금액만 증가')
        self.assertEqual(by['B']['구분'],'금액·비중 증가')
        h={'a':{'시장':200,'A':80,'B':60},'b':{'시장':100,'A':50,'B':20}}
        self.assertEqual([r['구분'] for r in compare(h,1)['rows']],['비중만 증가','금액·비중 감소'])
        h['b']['A']=None
        self.assertEqual(len(compare(h,1)['rows']),1)
        with self.assertRaises(ValueError):
            compare(h,5)

    def test_dated(self):
        idx=json.loads((ROOT/'krx_indices.json').read_text())
        for mode in MODES:
            data=json.loads((ROOT/('kr_themes.json' if mode=='BASKET' else 'kr_sectors.json')).read_text())
            today=date.fromisoformat(data['date'])
            use=load_series(data,mode,idx,today)
            self.assertEqual(max(use),data['date'])
            for n in (1,5,10):
                stats=compare(use,n)
                self.assertLess(max(stats['before']),min(stats['after']))
                for row in stats['rows']:
                    name=row['업종']
                    expected=sum(use[d][name] for d in stats['after'])/sum(use[d]['시장'] for d in stats['after'])
                    self.assertAlmostEqual(expected*100,row['현재 비중(%)'])
                    self.assertAlmostEqual(sum(use[d][name] for d in stats['after'])/(n*EOK),row['현재 일평균(억원)'])
                    if mode=='BASKET':
                        self.assertEqual(len(members(data,name,n,stats)),len(BASKETS[name]))
            with self.assertRaises(ValueError):
                load_series(data,mode,idx,date(2020,1,1))
            wrong=dict(data,history=dict(data['history']))
            wrong['history'].pop(sorted(use)[-4])
            with self.assertRaises(ValueError):
                load_series(wrong,mode,idx,today)

    def test_no_invented_dates(self):
        old=json.loads((ROOT/'kr_sectors.json').read_text())['history']
        idx={d:{} for d in old}
        idx['2099-01-02']={}
        self.assertEqual(collect(idx,old,lambda api,d:[]),old)
        partial=dict(old)
        partial.pop(sorted(old)[-4])
        with self.assertRaises(ValueError):
            collect(idx,partial,lambda api,d:[])


if __name__=='__main__':
    unittest.main()
