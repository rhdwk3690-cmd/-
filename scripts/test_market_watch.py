from datetime import date,datetime,timedelta
from unittest import TestCase,main
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.downturn import inspect
from market_watch import evaluate
from night_quote import KST,parse,status

class Watch(TestCase):
    def setUp(self):
        self.today=date(2026,12,11)
        days=[self.today-timedelta(days=n) for n in range(45)]
        self.days=[d.isoformat() for d in days if d.weekday()<5][:25][::-1]
        self.prices={d:{'KOSPI':[200-i,120,1000]} for i,d in enumerate(self.days)}
        self.breadth={d:{'KOSPI':[210-i*4,190+i*4,5,20,100]} for i,d in enumerate(self.days)}
        self.qa=dict(date=self.days[-1],status='verified',dd_count=4)

    def run_watch(self):
        return evaluate('KOSPI',self.prices,self.breadth,self.qa,self.days[-1],self.today)

    def test_alerts(self):
        self.assertEqual(self.run_watch()['level'],'경계')
        self.prices[self.days[-1]]['KOSPI'][0]=160
        self.assertEqual(self.run_watch()['level'],'급락 발생')
        self.prices[self.days[-1]]['KOSPI'][0]=195
        self.breadth[self.days[-1]]['KOSPI'][3]=23
        self.assertIn('상승 쏠림',self.run_watch()['hits'])

    def test_missing(self):
        self.qa['status']='withheld'
        with self.assertRaises(ValueError):self.run_watch()
        self.qa['status']='verified'
        self.breadth.pop(self.days[3])
        with self.assertRaises(ValueError):self.run_watch()

    def test_partial_never_treats_missing_breadth_as_clear(self):
        self.breadth[self.days[-1]]['KOSPI']=[None]*5
        with self.assertRaises(ValueError):self.run_watch()
        out=evaluate('KOSPI',self.prices,self.breadth,self.qa,self.days[-1],self.today,preview=True)
        self.assertEqual(out['level'],'일부 확인')
        self.assertIsNone(out['evidence'][2][1])
        self.assertIn('매도 압력',out['hits'])
        self.assertFalse(out['evidence'][3][1])

    def test_quiet(self):
        for d in self.days:
            self.prices[d]['KOSPI'][0]=200
            self.breadth[d]['KOSPI']=[200,180,5,20,100]
        self.qa['dd_count']=0
        self.assertEqual(self.run_watch()['level'],'관찰')
        self.today+=timedelta(days=5)
        with self.assertRaises(ValueError):self.run_watch()

class Downturn(TestCase):
    def setUp(self):
        self.today=date(2026,12,11)
        calendar=[self.today-timedelta(days=n) for n in range(310)]
        self.days=[d.isoformat() for d in calendar if d.weekday()<5][:205][::-1]
        self.anchor=self.days[-1]
        self.prices={d:{'KOSPI':[100,90,100]} for d in self.days}
        self.width={d:{'KOSPI':[200,200,0,10,100]} for d in self.days[-25:]}
        self.qa=dict(status='verified',dd_count=1,date=self.anchor,ftd=self.days[-2])
        self.part=dict(above=180,prior=220,valid=400,active=500)
        self.tech=dict(source='KRX Open API',days=self.days[-90:],date=self.anchor,
                       breadth50={'KOSPI':self.part})

    def read(self):
        return inspect('KOSPI',self.prices,self.width,self.qa,self.anchor,self.today,self.tech)

    def test_high_with_narrow_participation(self):
        self.prices[self.anchor]['KOSPI'][0]=101
        self.width[self.anchor]['KOSPI'][:2]=[100,300]
        r=self.read()
        self.assertTrue(r['high'] and r['divergence'])
        self.assertEqual(r['part']['change'],-10)
        self.assertFalse(r['rebound'])
        self.part['above']=240
        self.assertFalse(self.read()['divergence'])
        self.width[self.anchor]['KOSPI'][:2]=[300,100]
        self.assertTrue(self.read()['rebound'])
        self.qa['ftd']=self.days[-21]
        self.assertFalse(self.read()['rebound'])

    def test_volume_uses_previous_20_only(self):
        self.prices[self.anchor]['KOSPI']=[97,90,150]
        self.width[self.anchor]['KOSPI'][:2]=[80,320]
        self.assertTrue(self.read()['panic'])
        self.assertLess(self.read()['gap'],0)
        self.prices[self.anchor]['KOSPI'][2]=149
        self.assertFalse(self.read()['panic'])

    def test_stale_or_sparse_cross_section(self):
        self.part['active']=600
        self.assertIsNone(self.read()['part'])
        self.part['active']=500
        self.tech['date']=self.days[-2]
        r=self.read()
        self.assertIsNone(r['part'])
        self.assertIsNone(r['rebound'])
        self.assertIsNone(r['old'])
        self.qa['status']='withheld'
        with self.assertRaises(ValueError):self.read()

class Night(TestCase):
    header='출처,시장구분,상품명,결제월,체결시각,체결가,기준가격\n'
    line='KRX,야간,코스피200선물,202703,2026-12-11 22:10:00,500.25,500.00\n'
    now=datetime(2026,12,12,1,0,tzinfo=KST)
    def test_session(self):
        s=self.header+self.line+self.line.replace('11 22:10','12 00:59')
        rows=parse(s.encode('cp949'),self.now)
        self.assertEqual(len(rows),2)
        self.assertEqual(status(rows[0],self.now),'10분 초과 지연')
        self.assertEqual(status(rows[1],self.now),'최근 파일 체결')
        self.assertIn('종료',status(rows[-1],self.now+timedelta(hours=6)))
    def test_expiration(self):
        dec=self.line.replace('202703','202612')
        prior=dec.replace('11 22','10 01')
        self.assertEqual(parse((self.header+prior).encode(),self.now)[0]['month'],'202612')
        for expired in (dec.replace('11 22','10 18'),dec):
            with self.assertRaises(ValueError):
                parse((self.header+expired).encode(),self.now)

    def test_reject(self):
        for a,b in [('야간','정규'),('22:10','15:10'),('500.25','500.21'),('500.25','nan'),('11 22','12 05'),('11 22','06 22'),('KRX','X'),('202703','202603')]:
            with self.assertRaises(ValueError):parse((self.header+self.line.replace(a,b)).encode(),self.now)
        for extra in [self.line,self.line.replace('22:10','22:12').replace('202703','202706')]:
            with self.assertRaises(ValueError):parse((self.header+self.line+extra).encode(),self.now)
if __name__=='__main__':main()
