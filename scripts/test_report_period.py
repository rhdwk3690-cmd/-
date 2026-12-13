from datetime import date
from report_period import eligible
from freshness import recent_weekend

def run():
    def report(code, period, dt, status='ok'):
        return dict(code=code,period=period,filing_date=dt,status=status)
    rows = {'a':report('a','2026Q2','2026-08-14'),
            'b':report('b','2026Q3','2026-11-13'),
            'c':report('c','2026Q3','2026-11-16','partial'),
            'd':report('d','2026Q3','2026-12-12'),
            'e':report('e','2026Q4','2026-11-15'),
            'f':report('other','2026Q3','2026-11-13')}
    p, data=eligible(rows,list(rows),'2026-12-11')
    assert p=='2026Q3' and sorted(data)==['b','c']
    assert not eligible(rows,['a'],'2026-12-11')[1]
    assert list(eligible(rows,list(rows),'2026-09-20')[1])==['a']
    assert not eligible(rows,list(rows),'2027-04-10')[1]
    assert recent_weekend(date(2026,12,13),date(2026,12,11))
    assert not recent_weekend(date(2026,12,13),date(2026,12,10))
    assert not recent_weekend(date(2026,12,14),date(2026,12,11))
    print('PASS quarterly cutoffs, publication dates and weekend checks')

if __name__=='__main__':
    run()
