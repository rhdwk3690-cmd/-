"""As-observed market-environment daily journal; supplemental EOD stage.

Uses the same saved KRX index and breadth data as the Streamlit app.
Executes the EXACT current `oneil_market_state` and DD helper definitions taken
from app.py (without importing/rendering app.py), then market_signal_qa independent
replay and `market_regime.classify_environment`. Never fabricate earlier labels.
"""
from __future__ import annotations
import ast
import json
import os
from pathlib import Path
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
OUT=ROOT/'data'/'kr_market_regime_journal.json'
KST=ZoneInfo('Asia/Seoul')

def load_index(hist, name):
    import numpy as np
    import pandas as pd
    days=sorted(hist)
    frame=pd.DataFrame([hist[d][name] for d in days],index=pd.to_datetime(days),
                       columns=['Close','Low','Volume'])
    if (len(frame)<205 or not np.isfinite(frame.to_numpy(dtype=float)).all()
            or (frame<=0).any().any() or (frame.Low>frame.Close).any()
            or (frame.index.dayofweek>4).any() or (frame.index.to_series().diff().dt.days>12).any()):
        raise ValueError(f'{name}: invalid KRX index history')
    for n in (20,50,200):
        frame[f'MA{n}']=frame.Close.rolling(n).mean()
    frame.attrs.update(index_volume_source='KRX Open API · '+name,index_volume_matched=len(frame))
    return frame


def current_engine():
    """Extract deployed pure definitions; fail if changed/ambiguous instead of drifting."""
    import numpy as np
    import pandas as pd
    path=ROOT/'app.py'
    tree=ast.parse(path.read_text(encoding='utf-8'),filename=str(path))
    gain=[n for n in tree.body if isinstance(n,ast.Assign)
          and any(isinstance(t,ast.Name) and t.id=='ONEIL_FTD_GAIN' for t in n.targets)]
    dd=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_oneil_dd_asof']
    state=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='oneil_market_state']
    if len(gain)!=1 or len(dd)!=1 or not state:
        raise ValueError('deployed app market engine definitions changed')
    threshold=ast.literal_eval(gain[0].value)
    if isinstance(threshold,bool) or not isinstance(threshold,(int,float)) or not 0.005<=threshold<=0.025:
        raise ValueError('unsupported FTD threshold')
    # Actual installed app uses the last definition, wrapped by miner_volume.install.
    chosen=state[-1]
    needed={'_oneil_dd_asof','signal_volume_ok','ONEIL_FTD_GAIN'}
    referenced={n.id for n in ast.walk(chosen) if isinstance(n,ast.Name)}
    if not needed.issubset(referenced):
        raise ValueError('deployed engine API no longer compatible')
    def original_volume_ok(df):
        # Match miner_volume.install: 80 validated consecutive bars.
        if not {'Close','Low','Volume'}.issubset(df.columns) or len(df)<80:
            return False
        t=df[['Close','Low','Volume']].tail(80).apply(pd.to_numeric,errors='coerce')
        return bool(t.notna().all().all() and (t>0).all().all())
    node=ast.Module(body=[dd[0],chosen],type_ignores=[])
    ast.fix_missing_locations(node)
    ns={'pd':pd,'np':np,'ONEIL_FTD_GAIN':float(threshold),
        'signal_volume_ok':original_volume_ok}
    exec(compile(node,str(path),'exec'),ns,ns)
    fn=ns['oneil_market_state']
    def wrapped(frame):
        import pandas as pd
        empty=dict(status='판정 보류',day1=None,rally_days=0,ftd=None,dd=[],events=[],reason='')
        if len(frame)<80:
            empty['reason']='지수 일봉 80거래일 미만';return empty
        valid=frame[['Close','Low','Volume']].apply(pd.to_numeric,errors='coerce')
        valid=valid.notna().all(axis=1)&(valid>0).all(axis=1)
        if not bool(valid.iloc[-1]):
            empty['reason']='최신 거래일 거래량 미확인';return empty
        good=0
        for it in valid.iloc[::-1]:
            if not bool(it):break
            good+=1
        if good<80:
            empty['reason']=f'최근 연속 유효 거래량 {good}일';return empty
        clean=frame.tail(min(good,260)).copy()
        return fn(clean)
    return wrapped


def snapshot_flags(frame):
    close=frame['Close']
    if len(close)<205:
        raise ValueError('MA200 requires >=205 actual index observations')
    c=float(close.iloc[-1]);m20=float(close.tail(20).mean())
    m50=float(close.tail(50).mean());m200=float(close.tail(200).mean())
    return [bool(c>m20),bool(m20>m50),bool(c>m200),bool(m50>m200)]


def to_prices(frame):
    return [{'date':d.strftime('%Y-%m-%d'),'close':float(v)} for d,v in frame['Close'].items()]


def build_journal(hist, breadth, old, now):
    from dashboard_quality import combined
    from market_regime_journal import record_journal
    from market_regime import classify_environment, RULE_VERSION
    from market_signal_qa import assess_market_signal
    if sorted(hist)[-25:] != sorted(breadth)[-25:]:
        raise ValueError('KRX index and breadth sessions differ')
    frames={name:load_index(hist,name) for name in ('KOSPI','KOSDAQ')}
    prices={name:to_prices(frame) for name,frame in frames.items()}
    # Freeze legacy observations, including the final Yahoo snapshot. Only
    # compare overlapping prices from the same feed for revision detection.
    if old and old.get('records'):
        for market, rows in prices.items():
            legacy=old['index_closes'][market]
            first=next((r['date'] for r in old['records'] if r.get('source')=='KRX Open API'),None)
            if first:
                prices[market]=[r for r in rows if r['date']>=first]
            elif legacy:
                prices[market]=[r for r in rows if r['date']>legacy[-1]['date']]
            if not prices[market]:
                raise ValueError('No new KRX session since legacy observations')
    dates={name:frame.index[-1].strftime('%Y-%m-%d') for name,frame in frames.items()}
    signal=None
    if len(set(dates.values()))!=1:
        print(f'INDEX DATE MISMATCH; no new market label: {dates}',flush=True)
    else:
        day=next(iter(dates.values()))
        engine=current_engine()
        states={name:{'date':frame.index[-1],'flags':snapshot_flags(frame)}
                for name,frame in frames.items()}
        qa={name:assess_market_signal(frame,engine,now=now)
            for name,frame in frames.items()}
        adr=combined(breadth)
        if any(not 1400<=r['universe_total']<=5000 for r in adr['history']):
            raise ValueError('KRX stock coverage outside dashboard limits')
        if (frames['KOSPI'].index[-20:].to_series().diff().dt.days>8).any():
            raise ValueError('KRX ADR20 calendar gap')
        result=classify_environment(states,qa,adr,today=now.date())
        signal={
            'date':day,'code':result['code'],'environment':result['status'],
            'rule_version':RULE_VERSION,
            'price_flags':result['price_flags'],'dd_counts':result['dd_counts'],
            'ftd_count':result['ftd_count'],
            'adr20_date':result['adr20']['date'] if result['adr20'] else None,
            'adr20_value':result['adr20']['value'] if result['adr20'] else None,
            'reasons':result['reasons'],
            'index_close':{name:float(frame['Close'].iloc[-1]) for name,frame in frames.items()},
            'qa':{name:{key:qa[name].get(key) for key in ('status','reason','date','dd_count','ftd','market_status','source','matched')}
                  for name in frames},
            'source_date_verified':dates,
        }
        if result['code']=='withheld':
            raise ValueError('Classification withheld: '+'; '.join(result['reasons']))
        signal['source']='KRX Open API'
    return record_journal(old,incoming_prices=prices,signal=signal,
                          observed_at=now.isoformat(),through=now.date())


def run():
    def read(filename):
        return json.loads((OUT.parent/filename).read_text(encoding='utf-8'))
    hist=read('krx_indices.json')
    top=read('kr_flow.json')
    if top.get('date')!=max(hist) or top.get('status')!='verified':
        raise ValueError('TOP200 and index dates not verified')
    old=read(OUT.name) if OUT.exists() else None
    current=build_journal(hist,read('pulse_breadth.json'),old,datetime.now(KST))
    if current==old:
        print('JOURNAL UNCHANGED — no new signal or matured outcome',flush=True)
        return current
    OUT.parent.mkdir(parents=True,exist_ok=True)
    tmp=OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(current,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
    os.replace(tmp,OUT)
    matured=sum(1 for r in current['records'] for x in r['forward'].values() if x['status']=='mature')
    print(f'JOURNAL VERIFIED AND STORED records={len(current["records"])} maturity_windows={matured} last={current["records"][-1]["date"] if current["records"] else "none"}',flush=True)
    return current


if __name__=='__main__':
    try:run()
    except Exception as exc:
        print(f'MARKET REGIME JOURNAL FAILED; previous file preserved: {type(exc).__name__}: {exc}',file=sys.stderr)
        raise SystemExit(1)
