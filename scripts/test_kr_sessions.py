"""Offline Seoul market boundary checks."""
from datetime import date, datetime
import unittest
from zoneinfo import ZoneInfo
import kr_sessions as cal
from collect_signal_close import target_day


class SessionTest(unittest.TestCase):
    def test_year_end(self):
        for day in ('2026-12-31','2027-01-01','2027-01-02','2027-01-03'):
            self.assertEqual(cal.session(date.fromisoformat(day)),date(2026,12,30))
        self.assertEqual(cal.age(date(2027,1,4),date(2026,12,30)),1)
        self.assertEqual(cal.age(date(2027,1,4),date(2027,1,5)),-1)
        self.assertEqual(cal.LATE_OPEN[date(2027,1,4)],10)

    def test_release(self):
        for stamp,expected in [('2027-01-01T12:00','2026-12-30'),
                               ('2027-01-04T10:00','2026-12-30'),
                               ('2027-01-05T07:59','2026-12-30'),
                               ('2027-01-05T08:00','2027-01-04')]:
            self.assertEqual(target_day(datetime.fromisoformat(stamp).replace(tzinfo=ZoneInfo('Asia/Seoul'))),expected)


if __name__=='__main__':
    unittest.main()
