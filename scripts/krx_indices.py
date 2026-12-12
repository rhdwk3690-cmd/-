"""Official KRX KOSPI and KOSDAQ daily OHLCV. Save only complete pairs."""
from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo
import json, math, time
from pulse import ROOT, get

def fetch(day):
    pair = {}
    for code, names in (('KOSPI', ('코스피','코스피지수','KOSPI')),('KOSDAQ', ('코스닥','코스닥지수','KOSDAQ'))):
        rows=get('idx/'+code.lower()+'_dd_trd',day)
        if not rows and not pair:
            return None
        hits=[r for r in rows if r['IDX_NM'].strip() in names]
        if len(hits)!=1:
            raise ValueError(f'{day} {code}: ambiguous index, first names {[r["IDX_NM"] for r in rows[:3]]}')
        x=hits[0]
        close,low,volume=float(x['CLSPRC_IDX']),float(x['LWPRC_IDX']),int(x['ACC_TRDVOL'])
        if not (math.isfinite(close) and 0<low<=close and volume>0):
            raise ValueError('Invalid index prices or volume')
        pair[code]=[close,low,volume]
    return pair

def main():
    anchor=date.fromisoformat(json.loads((ROOT/'kr_flow.json').read_text())['date'])
    if not 0 <= (datetime.now(ZoneInfo('Asia/Seoul')).date()-anchor).days <= 5:
        raise ValueError('stale TOP200 anchor')
    file=ROOT/'krx_indices.json'
    hist=json.loads(file.read_text()) if file.exists() else {}
    deadline=time.monotonic()+660
    for lag in range(440):
        day=anchor-timedelta(days=lag)
        if day.weekday()>=5: continue
        key=day.isoformat()
        if key not in hist:
            pair=fetch(key)
            if not pair:
                if not lag: raise ValueError('Empty anchor')
                continue
            hist[key]=pair
            print(key,len(hist),flush=True)
            file.write_text(json.dumps({k:hist[k] for k in sorted(hist)[-260:]},ensure_ascii=False)+'\n')
        if sum(k>=key for k in hist)>=220 or time.monotonic()>deadline: break
    if len(hist)<205: raise ValueError('Waiting for 205 official sessions')

if __name__=='__main__': main()
