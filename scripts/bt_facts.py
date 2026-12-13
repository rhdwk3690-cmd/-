"""Cache OpenDART report inputs for the 2026 TOP200 pilot. No keys or URLs in logs."""
from krx_technicals import metrics
from collections import defaultdict
from pathlib import Path
import json
import os
from concurrent.futures import ThreadPoolExecutor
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
    idx=json.loads((DATA/'krx_indices.json').read_text())
    quote=[read_day(day) for day in dates]
    need={1:set(),2:set(),3:set()}
    # Always evaluate the full last session independently for reconciliation.
    need[3].update(top(quote[-1]))
    for i,day in enumerate(dates[89:]):
        for c in top(quote[i+89]):
            m=quote[i+89][c][6]
            bars=[r[c][:4] if c in r and r[c][6]==m else None for r in quote[i:i+90]]
            t=metrics(bars,[idx[d][m][0] for d in dates[i:i+90]])
            if 'issue' in t or t['rs60']<=0 or t['plus']<=t['minus'] or t['adx']<20: continue
            if day<'2026-08-18': need[1].add(c)
            if '2026-07-01'<=day<'2026-11-17': need[2].add(c)
            if day>='2026-10-01': need[3].add(c)
    codes=set.union(*need.values())
    needed={(2026,3):need[3],(2026,2):need[2]|need[3],(2026,1):need[1]|need[2],
            (2025,4):need[1],(2025,3):need[1]}
    print('Report universe',[(p,len(t)) for p,t in needed.items()],flush=True)
    dart=Dart(os.environ['DART_API_KEY'])
    try:
        mapping,names=dart.get_corp_map()
    except Exception:
        raise RuntimeError('Cannot read OpenDART corporation map') from None
    tickers=sorted(codes & mapping.keys())
    print('Universe',len(codes),'Mapped',len(tickers),flush=True)
    records=defaultdict(dict)
    periods=list(needed)
    def fetch(query):
        yr,q,batch=query
        client=Dart(os.environ['DART_API_KEY'])
        try:
            return client.get('fnlttMultiAcnt.json',corp_code=','.join(mapping[c] for c in batch),
                              bsns_year=str(yr),reprt_code=REPORT_CODES[q]).get('list',[])
        except Exception as exc:
            raise RuntimeError('Report batch failed '+str(type(exc).__name__)) from None

    for yr,q in periods:
        period=f'{yr}Q{q}'
        n=0
        tickers=sorted(needed[yr,q] & mapping.keys())
        batches=[tickers[i:i+16] for i in range(0,len(tickers),16)]
        with ThreadPoolExecutor(max_workers=6) as pool:
            results=list(pool.map(fetch,[(yr,q,b) for b in batches]))
        for batch,items in zip(batches,results):
            for r in items:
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
        if n<100: raise ValueError('Insufficient statements')
    FACTS.parent.mkdir(exist_ok=True)
    FACTS.write_text(json.dumps(dict(dates=dates,names={c:names[c] for c in codes & mapping.keys()},records=records),
                                ensure_ascii=False,separators=(',',':')))


if __name__=='__main__':
    collect()
