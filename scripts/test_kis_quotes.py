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


class Quotes(unittest.TestCase):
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
                app=AppTest.from_string(src)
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
        app=AppTest.from_string(src)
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


if __name__=='__main__':
    unittest.main()
