"""Recover balances from FreeSIS 060 and 070 when the scheduled feed times out.

Paste official rows on stdin in KRW millions, including the last 5 saved dates.
Columns: YYYYMMDD  deposit  credit_total  credit_KOSPI  credit_KOSDAQ
Default is a dry run. Only the maintainer can commit the reviewed data file.
"""
import argparse
import json
from datetime import datetime
import sys

if __package__:
    from . import collect_kofia_liquidity as k
else:
    import collect_kofia_liquidity as k


def load_rows(lines, today):
    rows = {}
    for line in lines:
        if not line.strip():
            continue
        day, cash, credit, kospi, kosdaq = line.split()
        date = k.parse_date(day, today)
        if date in rows:
            raise k.ValidationError('duplicate date')
        values = [k.amount(x, day) for x in (cash, credit, kospi, kosdaq)]
        if abs(values[1]-values[2]-values[3]) > 2 or min(values) <= 0:
            raise k.ValidationError('check the totals and unit')
        rows[date] = values
    if not rows:
        raise k.ValidationError('no rows supplied')
    return rows


def from_tables(previous, today, rows):
    def fetch(service, start, end):
        return [dict(TMPV1=d.replace('-', ''), TMPV2=cash if service=='deposit' else credit,
                     TMPV3=kospi, TMPV4=kosdaq)
                for d,(cash,credit,kospi,kosdaq) in rows.items()
                if start.isoformat() <= d <= end.isoformat()]
    report = k.update(previous,today,fetch)
    if report['latest_date'] != max(rows):
        raise k.ValidationError('unexpected last date')
    for r in previous['history'][-5:]:
        if rows[r['date']] != [r[key] for key in ('deposit_million_krw','credit_million_krw',
                                                   'credit_kospi_million_krw','credit_kosdaq_million_krw')]:
            raise k.ValidationError('review prior values before changing any date')
    url = 'https://freesis.kofia.or.kr/stat/FreeSIS.do?parentDivId=MSIS10000000000000&serviceId=STATSCU01000000'
    report.update(data_access_method='Official FreeSIS daily tables 060/070, manually verified website recovery',
                  data_access_url=url+'60',credit_source_url=url+'70')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='update local data after reviewing official rows')
    args = parser.parse_args()
    today = datetime.now(k.KST).date()
    rows = load_rows(sys.stdin,today)
    previous = json.loads(k.DEST.read_text(encoding='utf-8'))
    result = from_tables(previous,today,rows)
    added = [r for r in result['history'] if r['date']>previous['latest_date']]
    print(json.dumps(added,ensure_ascii=False,indent=2))
    if added and args.apply:
        tmp = k.DEST.with_suffix('.import.tmp')
        tmp.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        tmp.replace(k.DEST)


if __name__=='__main__':
    main()
