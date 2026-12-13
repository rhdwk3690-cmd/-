"""Replay the latest published rows without any network or API key."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

import collect_kofia_liquidity as k


class TestCollector(unittest.TestCase):
    def setUp(self):
        self.snapshot = json.loads(k.DEST.read_text(encoding='utf-8'))
        self.history = self.snapshot['history']
        self.today = date.fromisoformat(self.history[-1]['date'])
        self.prior = dict(self.snapshot, history=self.history[:-11],
                          observations=len(self.history)-11, latest_date=self.history[-12]['date'])

    def replay(self, service, start, end):
        self.assertEqual(start.isoformat(), self.history[-16]['date'])
        self.assertEqual(end, self.today)
        return [dict(TMPV1=r['date'].replace('-', ''), TMPV2=r[service+'_million_krw'],
                     TMPV3=r.get('credit_kospi_million_krw'), TMPV4=r.get('credit_kosdaq_million_krw'))
                for r in reversed(self.history[-16:])]

    def test_recover_gap(self):
        report = k.update(self.prior, self.today, self.replay)
        self.assertEqual(report['history'], self.history)

    def test_reject_missing_and_mismatched_history(self):
        for change in ['duplicate', 'gap', 'unpaired', 'shift', 'missing_overlap']:
            def request(service, start, end):
                rows = self.replay(service, start, end)
                if change == 'duplicate':
                    rows.append(rows[-1])
                if change == 'gap' or (change == 'unpaired' and service == 'deposit'):
                    rows.pop(2)
                if change == 'shift' and service == 'deposit':
                    for row in rows[-3:]:
                        row['TMPV2'] += 100
                if change == 'missing_overlap':
                    rows.pop()
                return rows
            with self.subTest(change=change), self.assertRaises(k.ValidationError):
                k.update(self.prior, self.today, request)

    def test_official_table_import(self):
        from import_kofia_tables import from_tables, load_rows
        lines = [' '.join([r['date'].replace('-', '')]+[str(r[k]) for k in
                 ('deposit_million_krw','credit_million_krw','credit_kospi_million_krw','credit_kosdaq_million_krw')])
                 for r in self.history[-16:]]
        rows = load_rows(lines, self.today)
        report = from_tables(self.prior,self.today,rows)
        self.assertEqual(report['history'], self.history)
        with self.assertRaises(k.ValidationError):
            load_rows(lines+lines[:1], self.today)
        rows[self.prior['latest_date']][0] += 100
        with self.assertRaises(k.ValidationError):
            from_tables(self.prior,self.today,rows)

    def test_visible_tables(self):
        import kofia_daily as daily
        def row(r, keys):
            return [r['date'].replace('-', '/')]+[f'{r[key]:,}' for key in keys]
        dep = [row(r,['deposit_million_krw']) for r in self.history[-16:]]
        cred = [row(r,['credit_million_krw','credit_kospi_million_krw','credit_kosdaq_million_krw'])
                for r in self.history[-16:]]
        dep[0][0] = '1Row 1Column '+dep[0][0]
        a,b = daily.parse_table(dep,2),daily.parse_table(cred,4)
        self.assertEqual(daily.combine(self.prior,self.today,a,b)['history'],self.history)
        with self.assertRaises(k.ValidationError):
            daily.parse_table(cred+cred[:1],4)
        a.pop(max(a))
        with self.assertRaises(k.ValidationError):
            daily.combine(self.prior,self.today,a,b)

    def test_only_timeouts_use_tables(self):
        import kofia_daily as daily
        from unittest.mock import patch
        with patch.object(k,'run') as run, patch.object(daily,'recover') as recover:
            run.side_effect = k.ValidationError('HTTP 403')
            with self.assertRaises(k.ValidationError):
                daily.main()
            recover.assert_not_called()
            run.side_effect = URLError(TimeoutError())
            daily.main()
            recover.assert_called_once()

    def test_network_retry(self):
        from http.client import IncompleteRead
        opener=Mock()
        from unittest.mock import MagicMock
        good=MagicMock()
        good.__enter__.return_value=good
        good.status=200
        good.headers={'Content-Type':'application/json'}
        good.read.return_value=b'{"ds1":[]}'
        opener.open.side_effect=[IncompleteRead(b'{'),good]
        self.assertEqual(k.request_chunk('deposit',self.today,self.today,opener,lambda _:None),[])
        self.assertEqual(opener.open.call_count,2)
        good.read.return_value=b'{"no":'
        opener.open.side_effect=[good]
        with self.assertRaises(k.ValidationError):
            k.request_chunk('deposit',self.today,self.today,opener,lambda _:None,timeouts=(1,))

    def test_invalid_credit_split(self):
        with self.assertRaises(k.ValidationError):
            k.parse_service([dict(TMPV1=self.today.strftime('%Y%m%d'),TMPV2=30000000,TMPV3=1,TMPV4=1)],'credit',self.today)

    def test_timeout_keeps_file(self):
        with tempfile.TemporaryDirectory() as d:
            saved = Path(d)/'saved.json'
            saved.write_text(json.dumps(self.prior), encoding='utf-8')
            original = saved.read_bytes()
            with self.assertRaises(URLError):
                k.run(saved, self.today, Mock(side_effect=URLError(TimeoutError())))
            self.assertEqual(original, saved.read_bytes())

    def test_do_not_retry_http_denial(self):
        for code in (403, 429):
            opener = Mock()
            opener.open.side_effect = HTTPError(k.URL, code, '', {}, None)
            with self.assertRaises(k.ValidationError):
                k.request_chunk('deposit', self.today, self.today, opener, lambda _:None)
            opener.open.assert_called_once()


if __name__ == '__main__':
    unittest.main()
