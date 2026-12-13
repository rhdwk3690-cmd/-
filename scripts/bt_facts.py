"""Cache OpenDART report inputs for the 2026 TOP200 pilot. No keys or URLs in logs."""
from collections import defaultdict
from pathlib import Path
import json
import os
from collect_dart_quarters import Dart, REPORT_CODES

MARKETS = ('KOSPI','KOSDAQ')
DATA = Path(__file__).resolve().parents[1]/'data'
FACTS = Path('bt-facts')/'reports.json'


def read_day(day):
    rows = {}
    for market in MARKETS:
        quotes = json.loads((Path('bt-cache')/market/(day+'.json')).read_text())
        if len(quotes)<350 or rows.keys() & quotes.keys():
            raise ValueError(f'Invalid quotes {day}')
        rows.update({k:v+[market] for k,v in quotes.items()})
    return rows


def top(rows):
    return sorted(rows, key=lambda c:(-rows[c][5],c))[:200]


def collect():
    dates=sorted(json.loads((DATA/'krx_indices.json').read_text()))[-220:]
    codes=set().union(*(set(top(read_day(day))) for day in dates[89:]))
    dart=Dart(os.environ['DART_API_KEY'])
    try:
        mapping,names=dart.get_corp_map()
    except Exception:
        raise RuntimeError('Cannot read OpenDART corporation map') from None
    tickers=sorted(codes & mapping.keys())
    print('Universe',len(codes),'Mapped',len(tickers),flush=True)
    records=defaultdict(dict)
    for yr,q in [(2026,3),(2026,2),(2026,1),(2025,4),(2025,3),(2025,2),(2025,1)]:
        period=f'{yr}Q{q}'
        n=0
        for i in range(0,len(tickers),80):
            batch=tickers[i:i+80]
            try:
                raw=dart.get('fnlttMultiAcnt.json',corp_code=','.join(mapping[c] for c in batch),
                             bsns_year=str(yr),reprt_code=REPORT_CODES[q])
            except Exception as exc:
                raise RuntimeError('Report batch failed '+str(type(exc).__name__)) from None
            dart.cache.clear()
            for r in raw.get('list',[]):
                c=r.get('stock_code')
                if c not in batch or r.get('corp_code')!=mapping[c] or r.get('sj_div') not in ('IS','CIS'):
                    continue
                if str(r.get('bsns_year'))!=str(yr) or r.get('reprt_code')!=REPORT_CODES[q]:
                    raise ValueError('Wrong report period')
                if r.get('currency','KRW') not in ('KRW','',None): continue
                row={k:r.get(k) for k in ('rcept_no','fs_div','sj_div','account_nm','thstrm_dt',
                                          'thstrm_amount','thstrm_add_amount','frmtrm_amount')}
                records[c].setdefault(period,[]).append(row)
                n+=1
                if c=='005930' and r.get('fs_div')=='CFS' and r.get('account_nm') in ('매출액','영업이익'):
                    print(period,row,flush=True)
        print(period,n,flush=True)
        if n<200: raise ValueError('Insufficient statements')
    FACTS.parent.mkdir(exist_ok=True)
    FACTS.write_text(json.dumps(dict(dates=dates,names={c:names[c] for c in tickers},records=records),
                                ensure_ascii=False,separators=(',',':')))


if __name__=='__main__':
    collect()
