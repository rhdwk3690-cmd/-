import unittest
from bt_engine import simulate,performance

def run_portfolio(bars,**options):
    dates=list(range(len(bars)))
    sig=[[{'pass':True,'filing':'','period':'','code':'A','close':row[2],'atr':5,'atr_pct':5}] for row in bars]
    return simulate(dates,[{'A':row} for row in bars],sig,lambda i,c:dict(plus=40,minus=20,rs60=1),{},**options)

class Accounting(unittest.TestCase):
    def test_starting_equity(self):
        self.assertAlmostEqual(performance([100,80,90])['mdd'],-20)

    def test_gap(self):
        r=run_portfolio([[100,100,100,0,100,1,'K'],[110,100,104,4,105,1,'K'],[94,80,90,-14,82,1,'K']])
        a=r['trades'][0]
        self.assertEqual((a['signal'],a['entry'],a['buy'],a['sell'],a['reason']),(0,1,105,82,'갭 손절'))
        self.assertLess(a['ret'],100*(82/105-1))

    def test_cooldown(self):
        bars=[[105,89,100,0,100,1,'K']]*8
        a=run_portfolio(bars)
        b=run_portfolio(bars,cooldown=5)
        self.assertEqual((a['stops'],a['repeats']),(7,6))
        self.assertEqual([t['entry'] for t in b['trades']],[1,7])
        self.assertEqual(b['repeats'],1)
        self.assertEqual(run_portfolio(bars,stop=False)['stops'],0)

    def test_split(self):
        r=run_portfolio([[101,99,100,0,100,1,'K']]*2+[[51,49,50,0,50,1,'K']],fee=0)
        self.assertEqual((r['adjustments'],r['ret'],r['stops']),(1,0,0))


class Reports(unittest.TestCase):
    def test_lag_and_missing(self):
        from bt_run import available
        facts={1:dict(filed='2026-05-15',filing='2026-05-15'),2:dict(filed='2026-08-10',filing='2026-08-12')}
        self.assertEqual(available(facts,'2026-08-10'),facts[1])
        self.assertIsNone(available(facts,'2026-08-12'))
        self.assertEqual(available(facts,'2026-08-13'),facts[2])
        self.assertIsNone(available(facts,'2026-11-17'))

    def test_q4_and_dates(self):
        from bt_run import statements,available
        def rows(date,revenue,op):
            return [dict(rcept_no=date+'000001',sj_div='IS',fs_div='CFS',account_nm=k,thstrm_amount=v,
                         thstrm_add_amount=v,frmtrm_amount=int(v*.8)) for k,v in [('매출액',revenue),('영업이익',op)]]
        src={'2026Q1':rows('20260515',100,15),'2025Q4':rows('20260331',400,40),
             '2025Q3':rows('20251114',310,30),'2025Q1':rows('20250515',80,10)}
        self.assertTrue(available(statements(src),'2026-06-04')['pass'])
        src['2025Q3']=rows('20260612',310,20)
        self.assertIsNone(available(statements(src),'2026-06-04'))
        self.assertFalse(available(statements(src),'2026-06-15')['pass'])

if __name__=='__main__': unittest.main()
