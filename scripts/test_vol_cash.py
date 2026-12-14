from datetime import date
import json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from scripts.vol_cash import *


class CashStudy(unittest.TestCase):
    def test_costs_and_gap(self):
        x=trade([-.20,0.],[.10,.20],1.,[0.,1.],.001)
        self.assertAlmostEqual(x.gap.iat[0],-.20)
        self.assertAlmostEqual(x.nav.iat[0],.8*.999)
        self.assertAlmostEqual(x.nav.iat[1],.8*.999*1.2/1.001)
        self.assertAlmostEqual(x.cash.iat[1],0.)

    def test_nonoverlap_and_unfinished(self):
        daily=np.array([-.05,-.06,.10,.1,0.,0.,-.04,0.,0.,0.,0.,0.,-.10])
        path=pd.DataFrame({'daily':daily,'nav':(1+daily).cumprod()})
        self.assertEqual(events(path),[(0,5,True),(6,11,False)])

    def test_signal_causality(self):
        rng=np.random.default_rng(253)
        dates=pd.bdate_range('2025-01-01',periods=111)
        arr=rng.normal(0,.067,(111,3,3))
        arr[:,:,2]=np.abs(arr[:,:,:2]).max(axis=2)+.01
        w=np.array([.1,.2,.65])
        _,_,a,_=signals(dates,w,arr)
        arr[79:]=[.2,.18,.23]
        _,_,b,_=signals(dates,w,arr)
        for k in MODES:
            np.testing.assert_allclose(a[k][:20],b[k][:20])
            self.assertFalse(np.allclose(a[k][20:],b[k][20:]))

    def test_cached_history(self):
        read=lambda k:json.loads(Path('data/'+k+'.json').read_text())
        d=read('kr_volstudy')
        ds=read('kr_defense')
        cal=read('krx_indices')
        self.assertEqual(d['date'],ds['date'])
        w={'005930.KS':.25,'000660.KS':.25,'009150.KS':.25,'000150.KS':.25}
        for i,day in enumerate(d['days']):
            if day not in ds['history']:continue
            for c,r in ds['history'][day].items():
                if d['rows'][c][i] is not None:
                    self.assertEqual(d['rows'][c][i][:2],r)
        prep=inputs(d,{k:v for k,v in cal.items() if k<=d['date']},w,date.fromisoformat(d['date']))
        summary,x,e,info=run(prep)
        direct=(1+prep[2][WARM:,:,1]).cumprod(axis=0)@prep[1]
        np.testing.assert_allclose(x[HOLD].nav,direct)
        self.assertAlmostEqual(summary.loc[MATCH,'avg'],summary.loc[COMBO,'avg'])
        for k,v in x.items():
            self.assertTrue((v.cash.between(-1e-8,1+1e-8)).all())
            self.assertAlmostEqual(summary.loc[k,'total'],(1+v.daily).prod()-1)
        print('PASS volatility study',len(info),'sessions')


if __name__=='__main__':
    unittest.main()
