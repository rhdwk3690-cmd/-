"""Replay a real saved KRX session without network or production file writes."""
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import collect_signal_close as c
import collect_market_regime_journal
from market_regime_journal import SCHEMA


class CloseTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        hist, width = [c.read(c.DATA, name) for name in (c.INDEX,c.WIDTH)]
        self.day = max(hist.keys() & width.keys())
        self.now = datetime.fromisoformat(self.day+'T08:00:00+09:00') + timedelta(days=1)
        self.pair = hist[self.day]
        self.stocks = width[self.day]
        self.hist = {k:v for k,v in hist.items() if k < self.day}
        self.width = {k:v for k,v in width.items() if k < self.day}
        self.rank = dict(date=self.day, status='verified', top200=[{}]*200,
                         date_quality='official_requested_date')
        self.save(c.INDEX, self.hist)
        self.save(c.WIDTH, self.width)
        self.save(c.RANK, dict(self.rank, date=max(self.hist)))
        self.save(c.LOG, {'schema':SCHEMA,'records':[],'index_closes':None})
        self.fetch = self.mock('krx_indices.fetch', side_effect=lambda d:self.pair if d==self.day else None)
        self.breadth = self.mock('pulse.breadth', side_effect=lambda d:self.stocks if d==self.day else None)
        self.top = self.mock('collect_signal_close.official_rank', return_value=self.rank)

    def mock(self, name, **kw):
        p=patch(name, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def save(self,name,value):
        (self.root/(name+'.json')).write_text(json.dumps(value))

    def snapshot(self):
        return {p.name:p.read_bytes() for p in self.root.iterdir()}

    def test_clock(self):
        for when,day in [('2026-12-14T15:34','2026-12-11'),('2026-12-14T15:35','2026-12-11'),
                         ('2026-12-15T07:35','2026-12-11'),('2026-12-15T08:00','2026-12-14'),('2026-12-13T23:15','2026-12-11'),
                         ('2027-01-04T12:00','2026-12-30'),('2027-01-05T08:00','2027-01-04')]:
            self.assertEqual(c.target_day(datetime.fromisoformat(when+'+09:00')),day)

    def test_wait_and_partial(self):
        before=self.snapshot()
        self.fetch.side_effect=lambda d:None
        self.assertIn('미공개',c.collect(self.root,self.now))
        self.fetch.side_effect=lambda d:self.pair if d==self.day else None
        self.breadth.side_effect=lambda d:None
        self.assertIn('대기',c.collect(self.root,self.now))
        self.top.assert_not_called()
        self.assertEqual(self.snapshot(),before)

    def test_delayed_release_after_next_close(self):
        later=self.now+timedelta(days=1)
        while not c.sessions_kr.trading(later.date()-timedelta(days=1)):
            later+=timedelta(days=1)
        self.assertIn('복구 완료',c.collect(self.root,later))
        self.assertTrue(c.complete(self.root,self.day))
        self.assertFalse(c.complete(self.root,c.target_day(later)))
        record=c.read(self.root,c.LOG)['records'][-1]
        self.assertEqual(record['date'],self.day)
        self.assertEqual(record['observed_at_kst'],later.isoformat())
        before=self.snapshot()
        self.assertIn('미공개',c.collect(self.root,later))
        self.assertEqual(before,self.snapshot())

    def test_preserve_newer_rank_during_delayed_release(self):
        later=self.now+timedelta(days=1)
        while not c.sessions_kr.trading(later.date()-timedelta(days=1)):
            later+=timedelta(days=1)
        self.save(c.RANK,dict(self.rank,date=c.target_day(later)))
        before=self.snapshot()
        self.assertIn('미공개',c.collect(self.root,later))
        self.assertEqual(before,self.snapshot())

    def test_pending_does_not_verify_a_previous_day(self):
        with patch.object(c,'DATA',self.root),patch.object(c,'target_day',return_value=self.day),patch('builtins.print') as msg,patch('pulse.get',side_effect=lambda api,d: [] if d==self.day else [{}]) as probe:
            compare_published_close()
            self.assertIn('미반영',msg.call_args.args[0])
            self.assertEqual(probe.call_count,10)
            self.assertEqual({x.args[1] for x in probe.call_args_list},{max(self.hist),self.day})
            self.fetch.assert_not_called()
            self.top.assert_not_called()

    def test_wrong_date_and_rollback(self):
        self.top.return_value=dict(self.rank,date=max(self.hist))
        before=self.snapshot()
        with self.assertRaises(ValueError):
            c.collect(self.root,self.now)
        self.assertEqual(self.snapshot(),before)
        self.save(c.RANK,dict(self.rank,date=(self.now.date()+timedelta(days=1)).isoformat()))
        with self.assertRaises(ValueError):
            c.collect(self.root,self.now)

    def test_complete_then_skip(self):
        self.assertEqual(c.collect(self.root,self.now),'검증 완료')
        self.assertTrue(c.complete(self.root,self.day))
        r=c.read(self.root,c.LOG)['records'][-1]
        self.assertEqual(r['adr20_date'],self.day)
        self.assertTrue(all(q['status']=='verified' for q in r['qa'].values()))
        before=self.snapshot()
        self.fetch.reset_mock()
        self.assertEqual(c.collect(self.root,self.now),'이미 반영')
        self.fetch.assert_not_called()
        self.assertEqual(before,self.snapshot())

    def test_freeze_legacy_and_detect_subsequent_revision(self):
        from market_regime_journal import JournalError
        prior=max(self.hist)
        old_prices={m:[dict(date=prior,close=1.0)] for m in ('KOSPI','KOSDAQ')}
        old_label=dict(date=prior,code='watch',observed_at_kst=prior+'T17:00:00+09:00')
        self.save(c.LOG,dict(schema=SCHEMA, index_closes=old_prices,records=[old_label]))
        c.collect(self.root,self.now)
        j=c.read(self.root,c.LOG)
        self.assertEqual(j['index_closes']['KOSPI'][0]['close'],1.0)
        self.assertEqual([r['date'] for r in j['records']],[prior,self.day])
        j['index_closes']['KOSPI'][-1]['close']=1.0
        with self.assertRaises(JournalError):
            collect_market_regime_journal.build_journal(
                c.read(self.root,c.INDEX),c.read(self.root,c.WIDTH),j,self.now)

    def test_existing_rank_and_journal_validation(self):
        self.save(c.RANK,dict(self.rank,unified={'existing':True}))
        before=self.snapshot()
        with patch('collect_market_regime_journal.build_journal',side_effect=ValueError):
            with self.assertRaises(ValueError):
                c.collect(self.root,self.now)
        self.assertEqual(before,self.snapshot())
        c.collect(self.root,self.now)
        self.top.assert_not_called()
        self.assertTrue(c.read(self.root,c.RANK)['unified']['existing'])


def compare_published_close():
    # Read-only integration check. Never archive a historical signal.
    from krx_indices import fetch
    from pulse import breadth
    hist, width = c.read(c.DATA,c.INDEX), c.read(c.DATA,c.WIDTH)
    day = max(hist.keys() & width.keys())
    target = c.target_day(datetime.now(c.KST))
    if day != target or not c.complete(c.DATA,target):
        # A valid empty OutBlock does not tell us if the key still works.
        # Check each subscription against a known session, never publish it.
        from pulse import get
        endpoints = ('idx/kospi_dd_trd','idx/kosdaq_dd_trd','sto/stk_bydd_trd',
                     'sto/ksq_bydd_trd','etp/etf_bydd_trd')
        for stamp in dict.fromkeys((day,target)):
            counts = {api:len(get(api,stamp)) for api in endpoints}
            print(f'KRX 응답 건수 {stamp} {counts}',flush=True)
            if stamp != target and not any(counts.values()):
                raise ValueError('기존 거래일도 전부 빈 응답 · KRX 서비스와 인증 상태 점검 필요')
        print(f'::warning::목표일 {target} 마감 분석 미반영 · 마지막 공통 자료 {day}')
        return
    if fetch(day) != hist[day] or breadth(day) != width[day]:
        raise ValueError(f'{day} saved market data differs from live KRX response')
    rank = c.official_rank(day,datetime.now(c.KST))
    saved = c.read(c.DATA,c.RANK)
    if not c.rank_ok(rank,day):
        raise ValueError('KRX TOP200 unavailable')
    if c.rank_ok(saved,day) and rank['top200'] != saved['top200']:
        raise ValueError('KRX TOP200 changed')
    print(f'{day} · KRX 지수 2개, 시장 폭 2개, 거래대금 상위 200개 실조회 검증 완료')


if __name__ == '__main__':
    import sys
    if '--compare-published' in sys.argv:
        compare_published_close()
    else:
        unittest.main()
