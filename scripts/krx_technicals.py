"""End-of-day TOP200 technicals using one KRX calendar and raw KRW quotes."""
import json, math, sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
if __package__:
    from .pulse import ROOT, get
else:
    from pulse import ROOT, get

CACHE=Path('.krx-daily-v1')
OUT=ROOT/'kr_top_technicals.json'

def load_day(day,market):
    # bar = [high, low, close, delta, open, amount, name, market]
    # (H1/H2 계속 실험 원장이 시가·거래대금·종목명을 함께 쓴다)
    path=CACHE/(day+'-'+market+'.json')
    if path.exists():
        data=json.loads(path.read_text())
        rows=data.get('rows') or {}
        if data.get('day')==day and data.get('market')==market and len(rows)>=350 \
                and all(isinstance(v,list) and len(v)==8 for v in rows.values()):
            return rows
    api={'KOSPI':'stk','KOSDAQ':'ksq'}[market]
    rows=get('sto/'+api+'_bydd_trd',day)
    if len(rows)<400:
        raise ValueError(f'{day} {market}: missing market')
    result={}
    for r in rows:
        code=(r.get('ISU_SRT_CD') or r['ISU_CD']).strip().removeprefix('A')
        if len(code)!=6 or not code.isalnum(): continue
        if code in result: raise ValueError('duplicate security')
        try:
            high,low,close,delta,open_,value=[int(str(r[k]).replace(',','')) for k in
                ('TDD_HGPRC','TDD_LWPRC','TDD_CLSPRC','CMPPREVDD_PRC',
                 'TDD_OPNPRC','ACC_TRDVAL')]
        except (ValueError,TypeError): continue
        if high>=max(open_,close)>=min(open_,close)>=low>0 and value>0:
            result[code]=[high,low,close,delta,open_,value,
                          str(r.get('ISU_NM') or '').strip(),market]
    if len(result)<350: raise ValueError(f'{day} {market} insufficient quotes')
    path.write_text(json.dumps(dict(day=day,market=market,rows=result),separators=(',',':')))
    return result

def metrics(bars,idx):
    if len(bars)!=90 or len(idx)!=90 or any(x is None for x in bars):
        return dict(issue='90일 시세 부족 또는 거래 공백')
    high,low,prev=bars[0][0],bars[0][1],bars[0][2]
    atr=high-low
    up=down=0.
    adx=None
    for i,bar in enumerate(bars[1:],1):
        h,l,c,delta=bar[0],bar[1],bar[2],bar[3]
        if c-delta!=prev:
            return dict(issue='기준가 변경 · 비수정 시세 비교 보류')
        a,b=h-high,low-l
        tr=max(h-l,abs(h-prev),abs(l-prev))
        atr=(13*atr+tr)/14
        up=(13*up+(a if a>b and a>0 else 0))/14
        down=(13*down+(b if b>a and b>0 else 0))/14
        if i>=13 and up+down>0:
            dx=100*abs(up-down)/(up+down)
            adx=dx if adx is None else (13*adx+dx)/14
        high,low,prev=h,l,c
    if not atr or adx is None: return dict(issue='추세 산출 불가')
    result=dict(plus=100*up/atr,minus=100*down/atr,adx=adx,atr=atr,atr_pct=100*atr/prev)
    for n in (20,60):
        stock=100*(prev/bars[-1-n][2]-1)
        bench=100*(idx[-1]/idx[-1-n]-1)
        result['ret'+str(n)]=stock
        result['rs'+str(n)]=stock-bench
    if not all(math.isfinite(v) for v in result.values()): raise ValueError('nonfinite signal')
    return result

def breadth50(sessions):
    """Two 50-day means on the same tradable names, five sessions apart."""
    if len(sessions)!=55: raise ValueError('55 sessions required')
    common=set(sessions[0]).intersection(*sessions[1:])
    valid=now=prior=0
    for code in common:
        bars=[day[code] for day in sessions]
        if any(b[2]<=0 or (i and b[2]-b[3]!=bars[i-1][2]) for i,b in enumerate(bars)):
            continue
        prices=[b[2] for b in bars]
        valid+=1
        now+=int(prices[-1]*50>sum(prices[-50:]))
        prior+=int(prices[-6]*50>sum(prices[:50]))
    return dict(valid=valid,above=now,prior=prior,active=len(sessions[-1]))


def main():
    rank=json.loads((ROOT/'kr_flow.json').read_text())
    indices=json.loads((ROOT/'krx_indices.json').read_text())
    days=sorted(indices)[-90:]
    day=rank['date']
    stocks=rank['top200']
    if rank.get('status')!='verified' or rank.get('date_quality')!='official_requested_date' or len(days)!=90 or days[-1]!=day:
        raise ValueError('official KRX dates not aligned')
    if not 0<=(datetime.now(ZoneInfo('Asia/Seoul')).date()-date.fromisoformat(day)).days<=5:
        raise ValueError('stale ranking')
    if len(stocks)!=200 or len({r['ticker'] for r in stocks})!=200: raise ValueError('invalid TOP200')
    # H1/H2 계속 실험은 신호일 이전 125거래일이 필요해 전체 지수 구간을 받는다.
    all_days=[d for d in sorted(indices) if d<=day]
    CACHE.mkdir(exist_ok=True)
    for path in CACHE.glob('*.json'):
        if path.name[:10] not in all_days: path.unlink()
    history={r['ticker']:[] for r in stocks}
    sessions={'KOSPI':[],'KOSDAQ':[]}
    ledger_sessions=[]
    for d in all_days:
        merged={}
        for m in ('KOSPI','KOSDAQ'):
            quotes=load_day(d,m)
            merged.update(quotes)
            if d in days:
                if d>=days[-55]: sessions[m].append(quotes)
                for r in stocks:
                    if r['market']==m: history[r['ticker']].append(quotes.get(r['ticker']))
        ledger_sessions.append(merged)
        print('OK',d,flush=True)
    rows={}
    for r in stocks:
        code,m=r['ticker'],r['market']
        bars=history[code]
        if not bars[-1] or bars[-1][2]!=r['close']: raise ValueError('TOP200 close mismatch '+code)
        rows[code]=dict(market=m,close=r['close'],**metrics(bars,[indices[d][m][0] for d in days]))
    counts=Counter(x.get('issue','ok') for x in rows.values())
    print('coverage',counts,flush=True)
    if counts['ok']<100: raise ValueError('insufficient comparable history')
    breadth={m:breadth50(series) for m,series in sessions.items()}
    print('MA50 participation',day,breadth,flush=True)
    payload=dict(date=day,start=days[0],source='KRX Open API',days=days,rows=rows,
                 breadth50=breadth)
    # H1/H2 계속 실험 원장: 이 파일이 매일 커밋되므로 원장을 여기에 내장해
    # 누적하고, 같은 내용을 data/h1_h2_events.json에도 쓴다.
    try:
        try:
            from h1_h2_live import (load_dart_rows, load_prev_events,
                                    update_ledger, write_events_file)
        except ImportError:
            from scripts.h1_h2_live import (load_dart_rows, load_prev_events,
                                            update_ledger, write_events_file)
        ledger=update_ledger(all_days,ledger_sessions,load_prev_events(),
                             load_dart_rows())
        payload['h1_h2']=ledger
        write_events_file(ledger)
        print(f"H1/H2 ledger asof {ledger['asof']} events {len(ledger['events'])} "
              f"new {ledger['new_signals']}",flush=True)
    except Exception as exc:
        # 원장 실패가 기술지표 발행을 막지 않되, 실패를 숨기지 않는다.
        print(f'::warning::H1/H2 ledger update failed: {type(exc).__name__}: {exc}',
              flush=True)
        try:
            prev=json.loads(OUT.read_text(encoding='utf-8')).get('h1_h2')
        except (OSError,ValueError,AttributeError):
            prev=None
        payload['h1_h2']=prev or {'status':'error','events':[],
                                  'error':type(exc).__name__}
    OUT.write_text(json.dumps(payload,ensure_ascii=False,allow_nan=False,indent=1)+'\n',encoding='utf-8')

if __name__=='__main__': main()
