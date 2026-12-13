"""Offline contract tests. No network or credentials required."""
from datetime import datetime
from io import BytesIO
import json
from urllib.parse import parse_qs,urlsplit
import unittest
from scripts.data_portal import Client,PortalError,KST,refresh,ready_day,stocks,indices,etfs,read_day,compare

DAY='2026-12-10'
NEXT='2026-12-11'

class Mock:
    def __init__(self):
        self.raw=[dict(srtnCd=f'{i+1:06}',mrktCls='KOSPI' if i<700 else 'KOSDAQ',clpr='101',
                       hipr='102',lopr='98',trPrc=str(500000-i),itmsNm=f'종목{i}',vs='1')
                  for i in range(1800)]
        self.idx=[dict(idxNm=m,clpr='101.1',lopr='100.2',trqu='15500') for m in ('코스피','코스닥')]
        self.etf=[dict(srtnCd='A'+str(500000+i),itmsNm='ETF',trPrc='10',nav='100.99',stLstgCnt='50000')
                  for i in range(500)]

    def fetch(self,kind,day):
        return {'stock':self.raw,'index':self.idx,'etf':self.etf}[kind]

class Tests(unittest.TestCase):
    def test_paging(self):
        class Pages:
            def open(self,url,timeout):
                q=parse_qs(urlsplit(url).query)
                assert q['serviceKey']==['test+key=']
                assert q['basDt']==['20261210']
                num=int(q['pageNo'][0])
                b=dict(pageNo=num,totalCount=2,items=dict(item=[dict(basDt='20261210',v=num)]))
                return BytesIO(json.dumps(dict(response=dict(header={'resultCode':'00'},body=b))).encode())
        self.assertEqual([x['v'] for x in Client('test%2Bkey%3D',Pages()).fetch('stock',DAY)],[1,2])

    def test_fail_closed(self):
        class Bad:
            def open(self,url,timeout):
                raise RuntimeError(url)
        with self.assertRaises(PortalError) as e:Client('TEST_PRIVATE',Bad()).fetch('etf',DAY)
        self.assertNotIn('TEST_PRIVATE',str(e.exception))
        with self.assertRaises(PortalError):Client(' ')
        for stamp,count in [('20261211',1),('20261210',2)]:
            class Broken:
                def open(self,url,timeout):
                    b=dict(totalCount=count,pageNo=1,items=dict(item=dict(basDt=stamp)))
                    return BytesIO(json.dumps(dict(response=dict(header={'resultCode':'00'},body=b))).encode())
            with self.assertRaises(PortalError):Client('test',Broken()).fetch('index',DAY)

    def test_data(self):
        m=Mock()
        snap=read_day(m,DAY)
        self.assertEqual(len(snap['kr_flow']['top200']),200)
        self.assertEqual(snap['kr_flow']['top200'][0]['traded_krw'],500000)
        self.assertEqual(snap['pulse_breadth'][DAY]['KOSPI'][0],700)
        self.assertEqual(snap['pulse_etf'][DAY]['500000'][1:], [50000,100.99,10])
        self.assertEqual(snap['krx_indices'][DAY]['KOSDAQ'],[101.1,100.2,15500])
        self.assertEqual(len(compare(snap,snap)),4)
        for f,raw in [(stocks,m.raw),(indices,m.idx),(etfs,m.etf)]:
            with self.assertRaises(PortalError):f(raw+[raw[-1]])
        with self.assertRaises(PortalError):indices(m.idx[:1])
        with self.assertRaises(PortalError):etfs(m.etf[:3])

    def test_technical_coverage(self):
        from scripts.data_portal import technicals,bars
        from datetime import date,timedelta
        m=Mock()
        snap=read_day(m,DAY)
        values=bars(m.raw)
        days=[(date.fromisoformat(DAY)-timedelta(days=i)).isoformat() for i in range(90)]
        snap['krx_indices']={d:snap['krx_indices'][DAY] for d in days}
        def daily(d):
            i=days.index(d)
            return {c:[102-i,98-i,101-i,1] for c in values}
        out=technicals(snap,daily,lambda _:None)
        self.assertEqual(out['rows']['000001']['close'],101)
        self.assertGreater(out['rows']['000001']['rs60'],0)
        with self.assertRaises(PortalError):technicals(snap,lambda d:{},lambda _:None)

    def test_date_and_compare(self):
        now=lambda d,h:datetime(2026,12,d,h,tzinfo=KST)
        self.assertEqual(str(ready_day(now(13,20))),DAY)
        self.assertEqual(str(ready_day(now(14,12))),DAY)
        self.assertEqual(str(ready_day(now(14,13))),NEXT)
        m=Mock()
        base=read_day(m,DAY)
        new,(asof,checks)=refresh(m,base,now(14,14))
        self.assertEqual(asof,DAY)
        self.assertEqual(len(checks),4)
        self.assertEqual(new['kr_flow']['date'],NEXT)
        self.assertNotIn(NEXT,base['krx_indices'])
        self.assertEqual(base['kr_flow']['date'],DAY)
        with self.assertRaises(PortalError):refresh(m,new,now(13,9))
        m.raw[0]['trPrc']='1'
        with self.assertRaises(PortalError):refresh(m,base,now(14,14))
        self.assertEqual(base['kr_flow']['top200'][0]['traded_krw'],500000)
if __name__=='__main__':unittest.main()
