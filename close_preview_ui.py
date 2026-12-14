"""Dated KIS close preview. Never updates KRX files, journal or allocations."""
from datetime import datetime,timedelta,date
from math import isfinite
import streamlit as st
from scripts.kis_activity import request,dated,amount
from scripts.kis_quotes import KST,QuoteError
from scripts.collect_signal_close import target_day
from kis_ui import _feed,config,granted

def extend(history, raw, day):
    """Append only dated, completed sessions, checking prices and volume scale."""
    anchor=max(history)
    if anchor>=day:raise QuoteError('이미 반영된 마감일')
    bars={}
    for market,rows in raw.items():
        series={}
        for d,r in dated(rows,date.fromisoformat(day)):
            close=float(r['bstp_nmix_prpr'])
            low=float(r['bstp_nmix_lwpr'])
            vol=amount(r['acml_vol'])
            if not (isfinite(close) and 0<low<=close and vol>0):
                raise QuoteError('마감 일봉의 저가·거래량 확인 대기')
            series[d]=[close,low,vol]
        if day not in series:raise QuoteError(f'{market} {day} 일봉 미수신')
        dates=sorted(history)[-5:]
        if len(dates)<5 or sorted(d for d in series if d<=anchor)[-5:]!=dates:
            raise QuoteError('KRX와 한투의 공통 거래일 확인 대기')
        for d in dates:
            if abs(series[d][0]-history[d][market][0])>.051:
                raise QuoteError(f'{market} 이전 종가 대조 대기')
        # Some KIS series use thousands of shares, with rounding at the unit boundary.
        scales=[n for n in (1,1000) if all(abs(series[d][2]*n-history[d][market][2])<=max(n,history[d][market][2]*.005) for d in dates)]
        bars[market]={d:[c,l,v*scales[0] if len(scales)==1 else None] for d,(c,l,v) in series.items() if d>anchor}
    if set(bars)!={'KOSPI','KOSDAQ'} or bars['KOSPI'].keys()!=bars['KOSDAQ'].keys():
        raise QuoteError('두 시장의 일봉 날짜 불일치')
    additions=sorted(bars['KOSPI'])
    if len(additions)>5 or (date.fromisoformat(day)-date.fromisoformat(anchor)).days>12:
        raise QuoteError('장기 마감 공백 · KRX 원본 확인 필요')
    return {**history,**{d:{m:bars[m][d] for m in bars} for d in additions}}

def read_bars(call,day,code):
    """Walk back by the oldest actual date if the server limits a chart page."""
    cursor=date.fromisoformat(day)
    out=[]
    for page in range(4):
        params=dict(FID_COND_MRKT_DIV_CODE='U',FID_INPUT_ISCD=code,FID_PERIOD_DIV_CODE='D',
                    FID_INPUT_DATE_1=(cursor-timedelta(days=150)).strftime('%Y%m%d'),
                    FID_INPUT_DATE_2=cursor.strftime('%Y%m%d'))
        try:
            rows=list(dated(call('indexbars',params)['output2'],cursor))
        except (QuoteError,KeyError,TypeError,ValueError):
            if page:break
            raise
        if not rows:break
        out.extend(r for d,r in rows)
        if len(out)>=90:break
        cursor=date.fromisoformat(min(d for d,r in rows))-timedelta(days=1)
    return out

@st.cache_data(ttl=600,max_entries=4,show_spinner=False)
def daily(version,day,_cfg):
    def call(*args):return request(_feed(version),_cfg[0],_cfg[1],*args)
    return {m:read_bars(call,day,c) for m,c in [('KOSPI','0001'),('KOSDAQ','1001')]}

def native_series(history,raw,day,market):
    """For volume-sensitive math compare like with like for the entire replay."""
    series={}
    for d,r in dated(raw,date.fromisoformat(day)):
        c,l,v=float(r['bstp_nmix_prpr']),float(r['bstp_nmix_lwpr']),amount(r['acml_vol'])
        if not (isfinite(c) and 0<l<=c and v>0):return None
        series[d]=[c,l,v]
    dates=sorted(series)
    if len(dates)<80 or dates[-1]!=day or sorted(history)[-len(dates):]!=dates:return None
    # Validate recent closes precisely. Old revisions must not change index identity.
    for d in dates:
        tolerance=.051 if d in dates[-6:] else history[d][market][0]*.005
        if abs(series[d][0]-history[d][market][0])>tolerance:return None
    import pandas as pd
    return pd.DataFrame([series[d] for d in dates],index=pd.to_datetime(dates),columns=['Close','Low','Volume'])

def render(snapshot,engine):
    from dashboard_quality import saved
    from market_signal_qa import assess_market_signal
    day=target_day(datetime.now(KST))
    hist=saved('krx_indices')
    if not hist or day<=max(hist) or st.session_state.get('portal_snapshot'):return
    cfg=config()
    if not granted(cfg):return
    try:
        raw=daily(cfg[-1],day,cfg)
        merged=extend(hist,raw,day)
        cards=[]
        for market in ('KOSPI','KOSDAQ'):
            # Price-only calculations remain available if the volume comparison failed.
            import pandas as pd
            frame=pd.DataFrame([merged[d][market] for d in sorted(merged)],index=pd.to_datetime(sorted(merged)),
                               columns=['Close','Low','Volume'])
            if len(frame)<205:raise QuoteError('이동평균 이력 부족')
            for n in (20,50,200):frame[f'MA{n}']=frame.Close.rolling(n).mean()
            state=snapshot(frame)
            count=len(raw[market])
            reason=f'한투 일봉 {count}일 · 최소 80일 필요' if count<80 else f'한투 {count}일과 KRX 거래일·종가 대조 대기'
            audit={'reason':reason}
            check=native_series(merged,raw[market],day,market)
            if check is None and frame.Volume.notna().all():check=frame
            if check is not None:
                check.attrs.update(index_volume_source='한투 일봉 잠정 · '+market,index_volume_matched=len(check))
                audit=assess_market_signal(check,engine,preview=True)
                audit['basis']=f'한투 {len(check)}거래일' if check is not frame else 'KRX·한투 거래량 대조'
            cards.append((state,audit))
    except QuoteError as exc:
        st.caption('한투 마감 분석 대기 · '+str(exc))
        return
    except (ValueError,TypeError,KeyError,IndexError,OverflowError):
        st.caption('한투 마감 일봉 형식 확인 대기')
        return
    with st.container(border=True):
        st.markdown(f'**{day} 마감 분석 · 한투 일봉 잠정**')
        st.caption(f'추세 조건 {sum(sum(s["flags"]) for s,_ in cards)} / 8 · KRX {max(hist)}까지의 이력에 한투 마감 일봉을 추가해 계산')
        for col,name,(s,a) in zip(st.columns(2),('코스피','코스닥'),cards):
            col.metric(name,f"{s['close']:,.2f}",f"{s['pct']:+.2f}%",delta_color='inverse')
            col.caption(f"추세 {sum(s['flags'])}/4 · 20일선 {s['ma20']:,.1f} · 200일선 {s['ma200']:,.1f}")
            if a.get('status')=='verified':
                col.caption(f"잠정 DD {a['dd_count']}회 · FTD {a.get('ftd') or '없음'}")
                col.caption(a['basis']+' · 독립 검산 일치')
            else:col.caption('DD·FTD 보류 · '+(a.get('reason') or '거래량 대조 대기'))
        st.caption('전체 종목 등락이 필요한 ADR과 시장 환경은 아래 KRX 확정일 기준입니다. 잠정 분석은 기록과 추천 현금 비중에 반영하지 않습니다.')
