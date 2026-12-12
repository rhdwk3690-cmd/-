"""KRX only. Cache daily breadth aggregates and last 22 ETF snapshots."""
import json, os, time
from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1] / 'data'
S = requests.Session()

def get(api, day):
    for attempt in range(2):
        try:
            r = S.get('https://data-dbg.krx.co.kr/svc/apis/'+api,
                      headers={'AUTH_KEY': os.environ['KRX_API_KEY']},
                      params={'basDd': day.replace('-','')}, timeout=(8,35), allow_redirects=False)
            r.raise_for_status()
            rows = r.json()['OutBlock_1']
            if not isinstance(rows,list) or any(x['BAS_DD'] != day.replace('-','') for x in rows):
                raise ValueError('date mismatch')
            time.sleep(.4)
            return rows
        except requests.Timeout:
            if attempt: raise
            time.sleep(2)

def breadth(day):
    result = {}
    for m, api in [('KOSPI','stk'),('KOSDAQ','ksq')]:
        rows = get('sto/'+api+'_bydd_trd', day)
        if not rows and not result: return None
        if len(rows)<400 or len({x['ISU_CD'] for x in rows})!=len(rows): raise ValueError('stock coverage')
        active = [x for x in rows if x['ACC_TRDVAL'] not in ('','-') and int(x['ACC_TRDVAL'])>0]
        if len(active)<350: raise ValueError('active coverage')
        moves = [float(x['CMPPREVDD_PRC']) for x in active]
        amounts = sorted([int(x['ACC_TRDVAL']) for x in active], reverse=True)
        result[m] = [sum(v>0 for v in moves),sum(v<0 for v in moves),moves.count(0.0),
                     sum(amounts[:10]),sum(amounts)]
    return result

def etf(day):
    rows = get('etp/etf_bydd_trd', day)
    if not rows: return None
    if len(rows)<300: raise ValueError('ETF coverage')
    out = {}
    for x in rows:
        code=x['ISU_CD']
        if not code or code in out: raise ValueError('ETF duplicate')
        nav=x['NAV']
        out[code]=[x['ISU_NM'],int(x['LIST_SHRS']),None if nav in ('','-',None) else float(nav),int(x['ACC_TRDVAL'])]
    return out

def collect(name, fn, n):
    path=ROOT/('pulse_'+name+'.json')
    history=json.loads(path.read_text()) if path.exists() else {}
    anchor=date.fromisoformat(json.loads((ROOT/'kr_flow.json').read_text())['date'])
    if (datetime.now(ZoneInfo('Asia/Seoul')).date()-anchor).days>6: raise ValueError('stale TOP200')
    for lag in range(50):
        day=anchor-timedelta(days=lag)
        if day.weekday()>4: continue
        key=day.isoformat()
        if key not in history:
            values=fn(key)
            if not values:
                if lag==0: raise ValueError('empty anchor')
                continue
            history[key]=values
            print(name,key,len(values),flush=True)
            path.write_text(json.dumps({k:history[k] for k in sorted(history)[-n:]},ensure_ascii=False,allow_nan=False)+'\n')
        if sum(k>=key for k in history)>=n: break

if __name__=='__main__':
    failures=[]
    for name,fn,n in [('etf',etf,22),('breadth',breadth,32)]:
        try: collect(name,fn,n)
        except Exception as exc:
            failures.append(name)
            print(f'::error::{name} {type(exc).__name__} {str(exc)[:120]}',flush=True)

    if failures: raise SystemExit('Collection incomplete: '+', '.join(failures))
