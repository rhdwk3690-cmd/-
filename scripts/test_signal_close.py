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
        self.now = datetime.fromisoformat(self.day+'T15:35:00+09:00')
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
        for when,day in [('2026-12-14T15:34','2026-12-11'),('2026-12-14T15:35','2026-12-14'),
                         ('2026-12-15T07:35','2026-12-14'),('2026-12-13T23:15','2026-12-11')]:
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


if __name__ == '__main__':
    unittest.main()
