"""Comparable periods for the December year-end OpenDART collector."""
from datetime import date
import re


def period_end(period):
    match = re.fullmatch(r'(20[0-9]{2})Q([1-4])',str(period))
    if not match:
        return None
    q = int(match[2])
    return date(int(match[1]),3*q,(31,30,30,31)[q-1])


def available(row, code, day):
    if row.get('status') not in ('ok','partial') or row.get('code') != code:
        return False
    try:
        filed = date.fromisoformat(row['filing_date'])
        end = period_end(row.get('period'))
        return bool(end and end < filed <= date.fromisoformat(day))
    except (KeyError, TypeError, ValueError):
        return False


def target_period(rows, codes, day):
    """Compare like quarters. Do not keep using an old cohort during a feed outage."""
    asof = date.fromisoformat(day)
    # Conservative internal aging cutoffs, not legal filing deadlines.
    md = asof.month*100+asof.day
    y = asof.year
    floor = (f'{y}Q3' if md>=1120 else f'{y}Q2' if md>=820 else
             f'{y}Q1' if md>=520 else f'{y-1}Q4' if md>=401 else f'{y-1}Q3')
    return max([floor]+[rows[c]['period'] for c in codes if available(rows.get(c,{}),c,day)])


def eligible(rows, codes, day):
    period = target_period(rows, codes, day)
    return period, {c:rows[c] for c in codes if available(rows.get(c,{}),c,day)
                    and rows[c]['period']==period}
