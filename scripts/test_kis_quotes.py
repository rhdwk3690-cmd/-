"""Use only synthetic quotes and credentials, including in Streamlit tests."""
from datetime import datetime, timedelta
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
from scripts import kis_quotes as k

NOW = datetime(2026,12,14,11,0,tzinfo=k.KST)
CAL = tuple(sorted((NOW.date()-timedelta(days=i)).isoformat() for i in range(28)
                   if (NOW.date()-timedelta(days=i)).weekday()<5))
CANDLES = [{'stck_bsop_date':d.replace('-','')} for d in reversed(CAL)]
ROW = dict(bstp_nmix_prpr='2600.15',bstp_nmix_prdy_ctrt='0.50',acml_vol='8000000',
           ascn_issu_cnt='350',down_issu_cnt='500',stnr_issu_cnt='50')
D = {'rt_cd':'0','output1':ROW,'output2':CANDLES}
TOKEN = {'access_token':'test-token','expires_in':86400}


def reply(body, code=200):
    return Mock(status_code=code,json=lambda:body)


def paired_fixture():
    import pandas as pd
    from index_cards_ui import MARKETS
    days=pd.bdate_range(end=CAL[-2],periods=205)
    hist={d.strftime('%Y-%m-%d'):{m:[5000.] for m in MARKETS} for d in days}
    width={d:{m:[400,400,50,60,90] for m in MARKETS} for d in hist}
    states={m:dict(close=5000.,pct=-.8,date=days[-1],ma20=5000,ma200=5000,
                   short=('중립','#fbbf24'),long=('경계','#f87171')) for m in MARKETS}
    frames={m:pd.DataFrame({'Close':[5000.]*len(days)},index=days) for m in MARKETS}
    qa={m:dict(status='verified',market_status='상승 압박',dd_count=2,ftd='2026-12-08') for m in MARKETS}
    quotes=(k.Index(5050.,1.,900,350,45,520),k.Index(4900.,-2.,1000,600,70,1050))
    return k.Snapshot(quotes,NOW,CAL),states,frames,qa,hist,width


class Quotes(unittest.TestCase):
    def test_paired_cards_and_unchanged_closes(self):
        from index_cards_ui import combined,current
        snap,states,frames,qa,hist,width=paired_fixture()
        self.assertTrue(current(snap,NOW))
        for clock in (NOW+timedelta(seconds=21),NOW-timedelta(seconds=1),NOW.replace(hour=16)):
            self.assertFalse(current(snap,clock))
        for dates in (CAL[:-1],()):
            self.assertFalse(current(k.Snapshot(snap.indices,NOW,dates),NOW))
        html=combined(snap,states,frames,qa,hist,width)
        self.assertEqual(html.count('pair-live'),2)
        self.assertEqual(html.count('지수 상승 중에도'),1)
        for value in ('5,050.00','4,900.00','5,000.00','KRX 12/11 종가','DD 2회','FTD 12/08',
                      '19일 + 장중','장중 ADR20 추정','잠정 추세'):
            self.assertIn(value,html)
        self.assertEqual(frames['KOSPI'].Close.iloc[-1],5000.)
        self.assertEqual(max(hist),CAL[-2])
        html=combined(snap,states,frames,qa,{},width)
        self.assertNotIn('19일 + 장중',html)
        self.assertIn('대조 대기',html)

    def test_fragment_falls_back_to_settled_pair(self):
        snap,states,frames,qa,hist,width=paired_fixture()
        source="""from index_cards_ui import live_pair
from scripts.test_kis_quotes import paired_fixture
s,states,frames,audits,_,_=paired_fixture()
live_pair(states,frames,audits)"""
        app=AppTest.from_string(source,default_timeout=10)
        app.secrets['kis']=dict(app_key='fake-id',app_secret='fake-key',public_quotes=True)
        with patch('index_cards_ui.datetime',wraps=datetime) as dt,patch('index_cards_ui.saved',side_effect=[hist,width]),patch.object(k.Feed,'get',side_effect=[(snap,''),(None,'시세 확인 중')]) as get:
            dt.now.return_value=NOW
            app.run()
            self.assertFalse(app.exception)
            self.assertIn('pair-live',app.get('html')[0].proto.body)
            self.assertFalse(app.caption)
            app.run()
            self.assertFalse(app.exception)
            markup=app.get('html')[0].proto.body
            self.assertNotIn('pair-live',markup)
            self.assertTrue(any('시세 대기' in x.value for x in app.caption))
            self.assertEqual(markup.count('desk-index'),2)
            self.assertEqual(get.call_count,2)

    def test_https_fixed_routes_cache_and_rate(self):
        with patch.object(k.requests,'request',side_effect=[
                reply(TOKEN),reply(D),reply(D),reply({'rt_cd':'0','output':ROW}),
                reply({'rt_cd':'0','output':ROW})]) as http, patch.object(k,'datetime',wraps=datetime) as dt:
            dt.now.return_value=NOW
            f=k.Feed()
            pair,err=f.get('example','dummy')
            self.assertFalse(err)
            self.assertEqual(pair.sessions,CAL)
            self.assertEqual(f.get('example','dummy',True)[0],pair)
            self.assertEqual(http.call_count,3)
            f.poll_after=0
            self.assertEqual(f.get('example','dummy')[0].sessions,CAL)
            self.assertEqual(http.call_count,5)
            self.assertEqual([c.args[0] for c in http.call_args_list],['POST']+['GET']*4)
            for call in http.call_args_list:
                self.assertFalse(call.kwargs['allow_redirects'])
                self.assertIn(call.args[1],[k.HOST+'/oauth2/tokenP',k.QUOTES+'inquire-index-price',
                                             k.QUOTES+'inquire-index-daily-price'])
            self.assertEqual([c.kwargs['params']['FID_INPUT_ISCD'] for c in http.call_args_list[1:]],
                             ['0001','1001']*2)

    def test_pacing_and_one_rate_retry(self):
        rate=reply({'msg_cd':'EGW00201'},500)
        f=k.Feed()
        url=k.QUOTES+'inquire-index-price'
        with patch.object(k,'sleep') as sleep,patch.object(k.requests,'request',side_effect=[rate,reply(D),rate,rate]) as http:
            self.assertEqual(f._request(url),D)
            self.assertGreater(sleep.call_args.args[0],2.)
            with self.assertRaises(k.QuoteError):f._request(url)
            self.assertEqual(http.call_count,4)

    def test_bad_input(self):
        for key, val in [('acml_vol','-1'),('bstp_nmix_prpr','NaN'),
                        ('bstp_nmix_prdy_ctrt','inf'),('down_issu_cnt','-1')]:
            with self.assertRaises(k.QuoteError):
                k.parse_index(dict(ROW,**{key:val}))
        self.assertFalse(k.dates(CANDLES*2,NOW.date()))
        self.assertFalse(k.dates(CANDLES,NOW.date()-timedelta(days=1)))

    def test_no_partial_or_sensitive_errors(self):
        for bad in [reply({'msg1':'sensitive'},403),k.requests.Timeout('sensitive'),reply({})]:
            with patch.object(k.requests,'request',side_effect=[reply(TOKEN),reply(D),bad]) as http:
                f=k.Feed()
                for _ in range(2):
                    result,problem=f.get('example','sensitive',True)
                    self.assertIsNone(result)
                    self.assertTrue(problem)
                    self.assertNotIn('sensitive',problem)
                self.assertEqual(http.call_count,3)

    def test_adr_and_divergence(self):
        q=k.parse_index(ROW)
        self.assertTrue(q.divergence)
        snap=k.Snapshot((q,q),NOW,CAL)
        h={d:{'KOSPI':[400,400,10],'KOSDAQ':[400,400,10]} for d in CAL}
        h[CAL[-1]]={}
        self.assertEqual(k.provisional_adr(snap,h),round(100*(19*800+700)/(19*800+1000),2))
        self.assertIsNone(k.provisional_adr(k.Snapshot((q,q),NOW+timedelta(days=1),CAL),h))
        del h[CAL[-4]]
        self.assertIsNone(k.provisional_adr(snap,h))

    def test_rolling_preview_requires_aligned_history(self):
        dates=[NOW.date()-timedelta(days=i) for i in range(1,310)]
        h={d.isoformat():{m:[100.] for m in ('KOSPI','KOSDAQ')} for d in dates if d.weekday()<5}
        q=k.parse_index(dict(ROW,bstp_nmix_prpr='101',bstp_nmix_prdy_ctrt='1'))
        snap=k.Snapshot((q,q),NOW,CAL)
        trend=k.pending_trend(snap,h)
        self.assertEqual(trend[0],(100.05,100.02,100.005,4))
        self.assertEqual(trend[0],trend[1])
        self.assertIsNone(k.pending_trend(snap,dict(h,**{CAL[-1]:h[CAL[-2]]})))
        self.assertIsNone(k.pending_trend(snap,dict(h,**{CAL[-2]:{'KOSPI':[80],'KOSDAQ':[100]}})))
        self.assertIsNone(k.pending_trend(snap,{}))
        del h[CAL[-3]]
        self.assertIsNone(k.pending_trend(snap,h))

    def test_throttle(self):
        auth=k.Access()
        for _ in range(5):
            self.assertTrue(auth.verify('x','y'))
        self.assertIn('5분',auth.verify('y','y'))

    def test_public_view_requires_server_opt_in(self):
        src="from kis_ui import render\nrender()"
        creds = dict(app_key='example-broker-key', app_secret='example-broker-secret')
        with patch.object(k.requests,'request',side_effect=[
                reply(TOKEN),reply(D),reply(D)]) as http:
            for flag in (False, 'true', None, 1):
                blocked=AppTest.from_string(src)
                blocked.query_params['public_quotes']='true'
                blocked.secrets['kis']=dict(creds,public_quotes=flag)
                blocked.run()
                self.assertFalse(blocked.metric)
                self.assertFalse(blocked.exception)
                http.assert_not_called()
            for _ in range(2):
                app=AppTest.from_string(src,default_timeout=8)
                app.secrets['kis']=dict(creds,public_quotes=True)
                app.run()
                self.assertFalse(app.exception)
                self.assertFalse(app.text_input)
                self.assertFalse(app.button)
                self.assertEqual(len(app.metric),2)
                for value in (*creds.values(),TOKEN['access_token']):
                    self.assertNotIn(value,str(app.main))
            self.assertEqual(http.call_count,3)

    def test_private_view(self):
        src="from kis_ui import render\nrender()"
        app=AppTest.from_string(src,default_timeout=8)
        cfg=dict(app_key='test-k',app_secret='test-s',view_password='sample-passphrase-1234')
        with patch.object(k.Feed,'get',return_value=(k.Snapshot((k.parse_index(ROW),)*2,datetime.now(k.KST),CAL),'')) as get:
            app.run()
            self.assertFalse(app.text_input)
            app.secrets['kis']=dict(cfg,view_password='short')
            app.run()
            self.assertFalse(app.text_input)
            app.secrets['kis']=cfg
            app.run()
            self.assertEqual(len(app.text_input),1)
            app.text_input[0].input('incorrect')
            app.button[0].click().run()
            get.assert_not_called()
            self.assertTrue(app.warning)
            app.text_input[0].input(cfg['view_password'])
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertTrue(get.called)
            self.assertEqual(len(app.metric),2)
            other=AppTest.from_string(src)
            other.secrets['kis']=cfg
            other.run()
            self.assertFalse(other.metric)
            self.assertEqual(len(other.text_input),1)
            app.button(key='kis_lock').click().run()
            self.assertFalse(app.metric)
            self.assertFalse(app.exception)


class Activity(unittest.TestCase):
    def test_kis_cutoff_calendar(self):
        from scripts.kis_close import broker_day,common_day
        self.assertEqual(broker_day(NOW.replace(day=16,hour=7)), '2026-12-15')
        self.assertEqual(broker_day(NOW.replace(day=16,hour=15,minute=39)), '2026-12-15')
        self.assertEqual(broker_day(NOW.replace(day=16,hour=15,minute=40)), '2026-12-16')
        self.assertEqual(broker_day(NOW.replace(day=14,hour=8)), '2026-12-11')
        self.assertEqual(broker_day(NOW.replace(day=13,hour=16)), '2026-12-11')
        raw={m:[dict(stck_bsop_date='20261214')] for m in ('KOSPI','KOSDAQ')}
        self.assertEqual(common_day(raw,'2026-12-15'),'2026-12-14')
        raw['KOSDAQ'].append(dict(stck_bsop_date='20261215'))
        with self.assertRaises(k.QuoteError):common_day(raw,'2026-12-15')
        with self.assertRaises(ValueError):common_day(raw,'2026-12-14')

    def test_kis_technical_alignment(self):
        from scripts.kis_close import technical
        dates=sorted((NOW.date()-timedelta(days=i)).isoformat() for i in range(150)
                     if (NOW.date()-timedelta(days=i)).weekday()<5)[-90:]
        data=[dict(stck_bsop_date=d.replace('-',''),stck_hgpr=102+i,stck_lwpr=98+i,stck_clpr=100+i,
                   prdy_vrss=1,prdy_vrss_sign='2',acml_vol=1000,acml_tr_pbmn=189000) for i,d in enumerate(dates)]
        stock=dict(ticker='005930',market='KOSPI',close=189,traded_krw=189000)
        args=(Mock(return_value={'output2':data}),stock,dates,{d:{'KOSPI':[100]} for d in dates})
        self.assertGreater(technical(*args)['rs20'],0)
        data[-1]['acml_tr_pbmn']=1
        with self.assertRaises(k.QuoteError):technical(*args)
        last=data.pop()
        with self.assertRaises(k.QuoteError):technical(*args)
        data.append(dict(last,acml_tr_pbmn=189000))
        data.pop(0)
        self.assertIn('issue',technical(*args))

    def test_kis_scan(self):
        import broker_screen as b
        index={str(i):{} for i in range(100)}
        stocks=[{'종목코드':str(i),'가격(원)':100,'거래대금(원)':500-i,'종목명':str(i)} for i in range(220)]
        ranks=[stocks[:200],stocks[:100],stocks[120:]]
        with patch.object(b,'closing_rank',side_effect=ranks),patch.object(b,'technical',return_value=dict(ret20=3,rs20=2)):
            rank,idx,signals,leaders=b._scan(None,None,None,index,{})
        self.assertEqual(len(rank['top200']),200)
        self.assertEqual(rank['top200'][110]['market'],'KOSPI')
        self.assertEqual(len(signals['rows']),200)
        self.assertEqual(len(leaders['KOSDAQ']),20)
        with patch.object(b,'closing_rank',side_effect=[stocks[:200],stocks[:100],stocks[:100]]):
            with self.assertRaises(k.QuoteError):b._scan(None,None,None,index,{})

        state={}
        with patch.object(b,'closing_rank',side_effect=ranks),patch.object(
                b,'technical',side_effect=[b.CloseMismatch('mismatch')]+[dict(ret20=3,rs20=2)]*219):
            b._run(None,None,None,index,state)
        self.assertIn('failed',state)
        self.assertNotIn('rankings',state)
        self.assertNotIn('result',state)

    def test_foreign_panel_sources_and_units(self):
        from market_brief_ui import select_row, row_html, NAMES
        today=NOW.date()
        day=today.isoformat()
        data={'기준일':day,'외국인':-1.98,'기관':2,'개인':0}
        kis=(([data],None,NOW),'')
        row=select_row('코스닥',day,{},kis,today)
        self.assertIn('-1.98억',row_html('코스닥',row,day))
        self.assertEqual(row[1],'한투')
        self.assertIsNone(select_row(NAMES[2],day,{},kis,today))
        self.assertIn('파일 대기',row_html(NAMES[2],None,day))
        manual={NAMES[2]:{name:dict(contracts=n,net=0) for name,n in
                           zip(('외국인','기관합계','개인'),(123,-23,-100))}}
        future=select_row(NAMES[2],day,manual,kis,today)
        self.assertIn('+123계약',row_html(NAMES[2],future,day))
        self.assertNotIn('억',row_html(NAMES[2],future,day))
        data.pop('외국인')
        self.assertIsNone(select_row('코스닥',day,{},kis,today))
        data['외국인']=0
        self.assertIn('0억',row_html('코스닥',select_row('코스닥',day,{},kis,today),day))
        data['기준일']='2099-01-01'
        self.assertIsNone(select_row('코스닥',day,{},kis,today))

    def test_futures_flow(self):
        from kis_futures_flow import parse_futures
        from market_brief_ui import select_row,NAMES
        r=dict(stck_bsop_date='20261214',bstp_nmix_prpr='800',frgn_ntby_qty='-101',
               orgn_ntby_qty='89',prsn_ntby_qty='12',frgn_ntby_tr_pbmn='-20200')
        rows=parse_futures([r],NOW.date())
        self.assertEqual(rows[0]['외국인(억원)'],-202)
        kis=((rows,None,NOW),'')
        self.assertEqual(select_row(NAMES[2],None,{},kis,NOW.date())[2],[-101,89,12])
        for bad in [dict(r,frgn_ntby_qty='1.2'),dict(r,stck_bsop_date='20261215'),
                    dict(r,bstp_nmix_prpr='nan'),dict(r,orgn_ntby_qty='')]:
            with self.assertRaises((ValueError,k.QuoteError)):parse_futures([bad],NOW.date())

    def test_futures_card_uses_current_flow(self):
        from index_cards_ui import futures_line
        with patch('market_brief_ui.latest_futures',return_value=('2026-12-15','한투',[-100,75,25])):
            html=futures_line('KOSPI')
            self.assertIn('12-15 · 한투',html)
            self.assertIn('-100계약',html)
            self.assertIn('+75계약',html)
            self.assertEqual(futures_line('KOSDAQ'),'')
        with patch('market_brief_ui.latest_futures',return_value=None):
            self.assertIn('수신 대기',futures_line('KOSPI'))

    def test_market_dates_and_amounts(self):
        from scripts.kis_activity import flows,fetch
        day=NOW.date()
        sample=dict(stck_bsop_date='20261214',bstp_nmix_prpr='2500',frgn_ntby_tr_pbmn='-198',
                    prsn_ntby_tr_pbmn='103',orgn_ntby_tr_pbmn='95')
        call=Mock(return_value={'output':[sample]})
        rows,_=fetch(call,'market','코스닥',NOW,{'2026-12-14':{'KOSDAQ':[2500]}})
        self.assertEqual(call.call_args.args[1]['FID_INPUT_ISCD_1'],'KSQ')
        self.assertEqual(rows[0]['외국인'],-1.98)
        for invalid in ([sample,sample],[dict(sample,stck_bsop_date='20261215')],
                        [dict(sample,frgn_ntby_tr_pbmn='-')]):
            with self.assertRaises(ValueError):flows(invalid,day,{})
        with self.assertRaises(k.QuoteError):flows([sample],day,{'2026-12-14':700})
        with self.assertRaises(ValueError):fetch(call,'stock','123&X',NOW,{})
    def test_funds_crosscheck(self):
        from scripts.kis_activity import balances
        old=[dict(date=d,deposit_million_krw=80000134,credit_million_krw=20000300) for d in CAL[-4:]]
        items=[dict(bsop_date=d.replace('-',''),cust_dpmn_amt='800001',crdt_loan_rmnd='20000300') for d in CAL[-4:]]
        self.assertEqual(balances(items,NOW.date(),old)[0]['신용융자'],200003)
        with self.assertRaises(k.QuoteError):balances(items,NOW.date(),old[:1])
        with self.assertRaises(k.QuoteError):balances([dict(r,crdt_loan_rmnd='199900') for r in items],NOW.date(),old)
    def test_rank_page_and_day(self):
        from scripts.kis_activity import fetch,ranked
        row=dict(mksc_shrn_iscd='000001',hts_kor_isnm='가상',stck_prpr='10000',acml_vol='100',acml_tr_pbmn='1000000')
        api=Mock(side_effect=[{'output':[row],'_more':'M'},
                               {'output':[dict(row,mksc_shrn_iscd='000002')]},
                               {'output2':[dict(stck_bsop_date='20261211',acml_tr_pbmn='1000000',stck_clpr='10000')]}])
        rows,day=fetch(api,'rank','',NOW,{})
        self.assertEqual((len(rows),day),(2,'2026-12-11'))
        self.assertEqual(api.call_args_list[1].args[-1],'N')
        self.assertEqual(api.call_args_list[0].args[1]['FID_BLNG_CLS_CODE'],'3')
        self.assertEqual(len(ranked([dict(row,mksc_shrn_iscd='00088K'),dict(mksc_shrn_iscd='')])),1)
        with self.assertRaises(ValueError): ranked([row,row])
        with self.assertRaises(ValueError): ranked([dict(row,mksc_shrn_iscd='00088&')])
        with self.assertRaises(k.QuoteError): ranked([dict(row,acml_tr_pbmn='100')])
    def test_expanded_ranking(self):
        from scripts.kis_activity import expanded_rank,ranked
        end=NOW.replace(hour=19)
        base=[2500,11000,18000,29500,42000,67000,87000,133000,200000,325000]
        items=[]
        for i in range(400):
            price=base[i%10]+i
            vol=(1000000000-i*1000000)//price
            items.append(dict(mksc_shrn_iscd=f'{i:06d}',hts_kor_isnm='가상',stck_prpr=price,
                              acml_vol=vol,acml_tr_pbmn=price*vol))
        def call(kind,p):
            if kind=='bars':
                return {'output2':[dict(stck_bsop_date='20261214',stck_clpr=2500,acml_tr_pbmn=1000000000)]}
            low,high=int(p['FID_INPUT_PRICE_1'] or 0),int(p['FID_INPUT_PRICE_2'] or 10**9)
            return {'output':[r for r in items if low<=r['stck_prpr']<=high][:30]}
        initial=ranked(items[:30])
        self.assertEqual(expanded_rank(call,initial,'2026-12-14',end),ranked(items))
        for handler in (lambda *args:{'output':items[:30]},lambda *args:{'output':[]}):
            with self.assertRaises(k.QuoteError):expanded_rank(handler,initial,'2026-12-14',end)
        with self.assertRaises(k.QuoteError):expanded_rank(call,initial,'2026-12-14',NOW)
        with self.assertRaises(k.QuoteError):expanded_rank(call,initial,'2026-12-11',end)
    def test_slow_close_falls_back_immediately(self):
        from concurrent.futures import Future
        from time import monotonic
        import close_loader
        future=Future()
        job=(future,monotonic())
        with patch.object(close_loader.st,'fragment',lambda **kw: lambda fn:fn), patch.object(close_loader.st,'caption') as status:
            self.assertFalse(close_loader.ready(job))
            self.assertIn('KRX',status.call_args.args[0])
            future.set_result((None,None))
            self.assertTrue(close_loader.ready(job))
            self.assertEqual(status.call_count,1)

    def test_dated_close_and_independent_volume(self):
        from close_preview_ui import extend
        base={d:{m:[2500,2400,1000000] for m in ('KOSPI','KOSDAQ')} for d in CAL[:-1]}
        data={m:[dict(stck_bsop_date=d.replace('-',''),bstp_nmix_prpr='2500',bstp_nmix_lwpr='2400',acml_vol='1000') for d in CAL] for m in ('KOSPI','KOSDAQ')}
        merged=extend(base,data,CAL[-1])
        self.assertEqual(merged[CAL[-1]]['KOSPI'][2],1000000)
        self.assertNotIn(CAL[-1],base)
        data['KOSDAQ'][-2]['acml_vol']='1200'
        self.assertIsNone(extend(base,data,CAL[-1])[CAL[-1]]['KOSDAQ'][2])
        data['KOSPI'][-2]['bstp_nmix_prpr']='2510'
        with self.assertRaises(k.QuoteError):extend(base,data,CAL[-1])
        with self.assertRaises(k.QuoteError):extend(base,{'KOSDAQ':data['KOSDAQ'][:-1]},CAL[-1])

    def test_bounded_index_history(self):
        from close_preview_ui import read_bars
        def bars(kind,params):
            self.assertEqual(kind,'indexbars')
            end=datetime.strptime(params['FID_INPUT_DATE_2'],'%Y%m%d').date()
            days=[end-timedelta(days=i) for i in range(48)]
            return {'output2':[dict(stck_bsop_date=d.strftime('%Y%m%d')) for d in days if d.weekday()<5][:30]}
        call=Mock(side_effect=bars)
        result=read_bars(call,CAL[-1],'1001')
        self.assertEqual(len({r['stck_bsop_date'] for r in result}),90)
        self.assertEqual(call.call_count,3)

    def test_native_volume_requires_contiguous_dates(self):
        from close_preview_ui import native_series
        days=sorted((NOW.date()-timedelta(days=i)).isoformat() for i in range(135) if (NOW.date()-timedelta(days=i)).weekday()<5)
        hist={d:{'KOSDAQ':[710,700,99000]} for d in days}
        raw=[dict(stck_bsop_date=d.replace('-',''),bstp_nmix_prpr='710',bstp_nmix_lwpr='700',acml_vol='102') for d in days]
        self.assertEqual(native_series(hist,raw,days[-1],'KOSDAQ').iloc[-1].Volume,102)
        self.assertIsNone(native_series(hist,raw[-79:],days[-1],'KOSDAQ'))
        self.assertIsNone(native_series(hist,raw[:10]+raw[11:],days[-1],'KOSDAQ'))
        raw[30]['bstp_nmix_prpr']='730'
        self.assertIsNone(native_series(hist,raw,days[-1],'KOSDAQ'))

    def test_supplement_never_modifies_official_balances(self):
        from kofia_runtime import supplement
        from scripts.collect_kofia_liquidity import SOURCE
        prev=CAL[-3]
        base=dict(source=SOURCE,status='official_source_validated',unit='KRW_million',latest_date=prev,
                  history=[dict(date=prev,deposit_million_krw=90000020,credit_million_krw=20000002)])
        items=[{'기준일':d,'예탁금':900000,'신용융자':200000} for d in reversed(CAL[-3:])]
        live=supplement(base,(items,None,NOW),CAL)
        self.assertEqual(live['latest_date'],CAL[-1])
        self.assertEqual(live['history'][-1]['deposit_million_krw'],90000000)
        self.assertEqual(live['official_through'],prev)
        self.assertEqual(len(base['history']),1)
        self.assertIs(supplement(base,(items[::2],None,NOW),CAL),base)
        items[-1]['예탁금']=800000
        self.assertIs(supplement(base,(items,None,NOW),CAL),base)

    def test_breadth_requires_dated_match(self):
        from scripts.kis_breadth import matching_counts,breadth_for
        bar=dict(stck_bsop_date='20261214',acml_vol='700000',bstp_nmix_prpr='2000',acml_tr_pbmn='123456')
        row=dict(bar,ascn_issu_cnt='501',down_issu_cnt='395',stnr_issu_cnt='32')
        self.assertEqual(matching_counts(row,bar,921),[501,395,32])
        for attr,val in [('acml_vol','0'),('acml_tr_pbmn','23'),('bstp_nmix_prpr','1999'),('stck_bsop_date','20261211'),('down_issu_cnt','-1')]:
            with self.assertRaises(ValueError):matching_counts(dict(row,**{attr:val}),bar,921)
        call=Mock(side_effect=[{'output2':[bar],'output1':{}},{'output':row}])
        self.assertEqual(breadth_for(call,'KOSPI','2026-12-14',bar,921)[0],[501,395,32])
        self.assertEqual(call.call_args_list[0].args[1]['FID_INPUT_DATE_1'],'20261214')

    def test_breadth_turnover_separation(self):
        from scripts.kis_breadth import breadth_for
        bar=dict(stck_bsop_date='20261214',acml_vol='700000',bstp_nmix_prpr='2000',acml_tr_pbmn='123456')
        row=dict(bar,ascn_issu_cnt='501',down_issu_cnt='395',stnr_issu_cnt='32',acml_vol='701000')
        def pair(other):
            call=Mock(side_effect=[{'output2':[bar],'output1':row},{'output':other},{'output1':{}}])
            return breadth_for(call,'KOSPI','2026-12-14',bar,921)[0]
        self.assertEqual(pair(row),[501,395,32])
        for bad in [dict(row,ascn_issu_cnt=502),dict(row,stck_bsop_date='20261211'),
                    dict(row,bstp_nmix_prpr='1999'),dict(row,down_issu_cnt=-1)]:
            self.assertIsNone(pair(bad))
        self.assertEqual(bar['acml_vol'],'700000')

    def test_breadth_is_preview_only(self):
        from scripts.kis_breadth import adr_preview
        from market_regime import classify_environment
        codes=('KOSPI','KOSDAQ')
        width={d:{m:[450,400,32,None,None] for m in codes} for d in CAL}
        day=CAL[-1]
        a=adr_preview(CAL,width,day)
        flags={m:dict(date=day,flags=[True,False,False,False]) for m in codes}
        audits={m:dict(status='verified',date=day,dd_count=2,ftd=None,market_status='관찰') for m in codes}
        self.assertEqual(a['adr20']['value_pct'],112.5)
        self.assertEqual(classify_environment(flags,audits,a,today=NOW.date())['code'],'withheld')
        self.assertEqual(classify_environment(flags,audits,a,today=NOW.date(),preview=True)['code'],'watch')
        width[day]['KOSDAQ']=[None]*5
        self.assertIsNone(adr_preview(CAL,width,day))

    def test_sensitivity_is_separate_from_observed_adr(self):
        from market_regime import breadth_sensitivity,classify_environment
        markets=('KOSPI','KOSDAQ')
        w={d:{m:[600,400,30] for m in markets} for d in CAL[:-1]}
        states={m:dict(date=CAL[-1],flags=[True,False,False,False]) for m in markets}
        audits={m:dict(date=CAL[-1],status='verified',dd_count=2,ftd=None,market_status='관찰') for m in markets}
        result=classify_environment(states,audits,None,today=NOW.date(),preview=True)
        self.assertIn('반등 관찰',breadth_sensitivity(result,audits,list(CAL),w)['status'])
        self.assertIsNone(result['adr20'])
        self.assertEqual(result['code'],'withheld')
        w={d:{m:[500,500,30] for m in markets} for d in CAL[:-1]}
        self.assertIsNone(breadth_sensitivity(result,audits,list(CAL),w)['status'])
        w.pop(CAL[0])
        self.assertIsNone(breadth_sensitivity(result,audits,list(CAL),w))

    def test_isolated_panels(self):
        from kis_activity_ui import _book
        _book.clear()
        sample=dict(stck_bsop_date='20261211',bstp_nmix_prpr='5064.32',frgn_ntby_tr_pbmn='-198',
                    prsn_ntby_tr_pbmn='103',orgn_ntby_tr_pbmn='95')
        src="from kis_activity_ui import flows\nflows()"
        def response(feed,key,secret,kind,params):
            self.assertEqual(kind,'market')
            price='5064.32' if params['FID_INPUT_ISCD']=='0001' else '707.88'
            return {'output':[dict(sample,bstp_nmix_prpr=price)]}
        with patch('kis_futures_flow.request',side_effect=response), \
                patch('kis_activity_ui.request',side_effect=response) as req, \
                patch('dashboard_quality.saved',return_value={'2026-12-11':{'KOSPI':[5064.32],'KOSDAQ':[707.88]}}), \
                patch('kis_activity_ui.datetime',wraps=datetime) as clock:
            clock.now.return_value=NOW
            a=AppTest.from_string(src)
            a.run()
            req.assert_not_called()
            a.secrets['kis']={'app_key':'test-k', 'app_secret':'sample-private-string','public_quotes':True}
            a.run()
            self.assertFalse(a.exception)
            self.assertEqual(len(a.metric),6)
            self.assertNotIn('sample-private-string',str(a.main))
            a.run()
            self.assertEqual(req.call_count,2)


class NightTests(unittest.TestCase):
    def setUp(self):
        from scripts import kis_night
        self.n = kis_night
        self.now = datetime(2026,12,15,1,35,tzinfo=k.KST)
        self.day = self.n.session_start(self.now)
        self.body = dict(output1=dict(futs_shrn_iscd='A01703',futs_prdy_clpr='500.00',futs_prpr='501.25'),
                         output2=[self.bar('253000'),self.bar('235900'),self.bar('153000'),
                                  self.bar('255000'),self.bar('230000','0')])

    def bar(self,hour,vol='2'):
        return dict(stck_bsop_date='20261214',stck_cntg_hour=hour,cntg_vol=vol,futs_prpr='501.25')

    def test_night_only(self):
        query=self.n.params(self.day,self.now)
        self.assertEqual(query['FID_INPUT_HOUR_1'],'253500')
        self.assertEqual(query['FID_INPUT_DATE_1'],'20261214')
        self.assertEqual(query['FID_INPUT_ISCD'],'A01703')
        self.assertEqual(query['FID_COND_MRKT_DIV_CODE'],'CM')
        feed=k.Feed()
        with patch.object(feed,'_auth'), patch.object(feed,'_request',return_value=self.body) as read:
            feed.token='synthetic'
            self.n.request(feed,'test','test',query)
            self.assertEqual(read.call_args.kwargs['headers']['tr_id'],'FHKIF03020200')
            self.assertTrue(read.call_args.args[0].endswith('/quotations/inquire-time-fuopchartprice'))
        rows=self.n.bars(self.body,self.day,self.now)
        self.assertEqual([r['stamp'].strftime('%d %H:%M') for r in rows],['14 23:59','15 01:30'])
        self.assertEqual(rows[-1]['reference'],500.0)
        self.body['output1']['futs_shrn_iscd']='A01612'
        with self.assertRaises(k.QuoteError): self.n.bars(self.body,self.day,self.now)

    def test_closed_and_roll(self):
        for h in (6,13,17):
            self.assertEqual(self.n.params(self.day,self.now.replace(hour=h))['FID_INPUT_HOUR_1'],'300000')
        self.assertEqual(self.n.session_start(NOW).isoformat(),'2026-12-11')
        self.assertEqual(self.n.front(self.day.replace(day=9)),'202612')
        self.assertEqual(self.n.front(self.day.replace(day=10)),'202703')
        self.assertFalse(self.n.bars(self.body,self.day.replace(day=11),self.now))
        self.body['output2'][0]['futs_prpr']='510.01'
        with self.assertRaises(ValueError): self.n.bars(self.body,self.day,self.now)

    def test_error_cache_and_recovery(self):
        book=self.n.NightBook()
        call=Mock(return_value=self.body)
        self.assertEqual(len(book.read(call,self.now)[0]),2)
        book.read(call,self.now)
        self.assertEqual(call.call_count,1)
        call.side_effect=ValueError('do-not-display')
        rows,problem=book.read(call,self.now.replace(hour=12))
        self.assertTrue(problem)
        self.assertNotIn('do-not-display',problem)
        self.assertEqual(len(rows),2)
        book.until=0
        call.side_effect=None
        self.body['output2']=[self.bar('300000')]
        rows,problem=book.read(call,self.now.replace(hour=12))
        self.assertFalse(problem)
        self.assertEqual(len(rows),3)

    def test_card(self):
        raw="""from unittest.mock import patch
from datetime import datetime
from scripts.night_quote import KST
import night_ui
row=dict(stamp=datetime(2026,12,12,6,tzinfo=KST),start=datetime(2026,12,11).date(),
         month='202703',price=501.25,reference=500.0)
with patch.object(night_ui,'automatic',return_value=([row],'')):
    night_ui.render()
"""
        a=AppTest.from_string(raw).run()
        self.assertFalse(a.exception)
        self.assertEqual(a.metric[0].value,'501.25p')
        self.assertTrue(any('한투 · 1분봉' in c.value for c in a.caption))
        self.assertFalse(any('미연결' in c.value for c in a.caption))
        from night_ui import automatic
        with patch('night_ui.config',return_value=None),patch('night_ui._feed') as feed:
            self.assertFalse(automatic(self.now)[0])
            feed.assert_not_called()


if __name__=='__main__':
    unittest.main()
