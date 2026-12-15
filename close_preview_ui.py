"""Dated KIS close preview. Never updates KRX files, journal or allocations."""
from datetime import datetime,timedelta,date
from math import isfinite
import streamlit as st
from dashboard_notes import note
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


@st.cache_data(ttl=300,max_entries=4,show_spinner=False)
def intraday(version,day,_cfg):
    import scripts.kis_activity as _ka
    _ka.ROUTES['indexminute']=('inquire-time-itemchartprice','FHKST03010200')
    def call(*args):return _ka.request(_feed(version),_cfg[0],_cfg[1],*args)
    out={}
    for m,c in [('KOSPI','069500'),('KOSDAQ','229200')]:
        try:
            vals=[]
            for _h in ('153000','143000','133000','123000','113000','103000','093000'):
                rows=call('indexminute',dict(FID_ETC_CLS_CODE='',FID_COND_MRKT_DIV_CODE='J',
                    FID_INPUT_ISCD=c,FID_INPUT_HOUR_1=_h,FID_PW_DATA_INCU_YN='N',FID_FAKE_TICK_INCU_YN='N'))['output2']
                vals=[float(r.get('bstp_nmix_prpr') or r.get('stck_prpr')) for r in reversed(rows) if (r.get('bstp_nmix_prpr') or r.get('stck_prpr'))]+vals
                if len(vals)>300:break
            if len(vals)>10:out[m]=vals
        except Exception as e:
            out['_err']=str(e)[:120]
    return out


@st.cache_data(ttl=600,max_entries=4,show_spinner=False)
def kis_flow(version,day,_cfg):
    import scripts.kis_activity as _ka
    out={}
    for m,c in [('KOSPI','0001'),('KOSDAQ','1001')]:
        try:
            rows=_ka.request(_feed(version),_cfg[0],_cfg[1],'market',
                dict(FID_COND_MRKT_DIV_CODE='U',FID_INPUT_ISCD=c,
                     FID_INPUT_DATE_1=day.replace('-',''),FID_INPUT_DATE_2=day.replace('-','')))['output']
            r=rows[0] if isinstance(rows,list) else rows
            out[m]=dict(individual=int(float(r.get('prsn_ntby_tr_pbmn',0)))*1000000,
                        foreign=int(float(r.get('frgn_ntby_tr_pbmn',0)))*1000000,
                        institution=int(float(r.get('orgn_ntby_tr_pbmn',0)))*1000000)
        except Exception:
            pass
    return out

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

def render(snapshot,engine,integrated=False):
    from dashboard_quality import saved
    from market_signal_qa import assess_market_signal
    _now=datetime.now(KST)
    day=_now.date().isoformat() if _now.weekday()<5 and _now.hour>=9 else target_day(_now)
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
            cards.append((state,audit,frame))
    except QuoteError as exc:
        st.caption('한투 마감 분석 대기 · '+str(exc))
        return
    except (ValueError,TypeError,KeyError,IndexError,OverflowError):
        st.caption('한투 마감 일봉 형식 확인 대기')
        return
    if integrated:
        try:
            from dashboard_quality import saved as _sv
            _width=_sv('pulse_breadth')
            _listing={r['ticker']:r['market'] for r in _sv('kr_flow').get('top200',[])}
            _counts,_issues=_observed(cfg[-1],day,raw,_width,_listing,cfg)
            st.session_state['_preview_counts']=_counts
            st.session_state['_preview_flow']=kis_flow(cfg[-1],day,cfg)
        except Exception:
            pass
        return day, cards, cfg, merged, raw
    with st.container(border=True):
        st.markdown(f'**{day} 마감 분석 · 한투 일봉 잠정**')
        st.caption(f'추세 조건 {sum(sum(s["flags"]) for s,_a,_f in cards)} / 8 · KRX {max(hist)}까지의 이력에 한투 마감 일봉을 추가해 계산')
        for col,name,(s,a,_f) in zip(st.columns(2),('코스피','코스닥'),cards):
            col.metric(name,f"{s['close']:,.2f}",f"{s['pct']:+.2f}%",delta_color='inverse')
            col.caption(f"추세 {sum(s['flags'])}/4 · 20일선 {s['ma20']:,.1f} · 200일선 {s['ma200']:,.1f}")
            col.caption(f"200일선 대비 {100*(s['close']/s['ma200']-1):+.1f}% · 잠정")
            if a.get('status')=='verified':
                col.caption(f"잠정 DD {a['dd_count']}회 · FTD {a.get('ftd') or '없음'}")
                col.caption(a['basis']+' · 독립 검산 일치')
            else:col.caption('DD·FTD 보류 · '+(a.get('reason') or '거래량 대조 대기'))
        risk_preview(cfg,day,merged,raw,[(s,a) for s,a,_f in cards])
    return day

@st.cache_data(ttl=600,max_entries=6,show_spinner=False)
def _observed(version,day,raw,width,listing,_cfg):
    from scripts.kis_breadth import gather
    def call(*args):return request(_feed(version),_cfg[0],_cfg[1],*args)
    return gather(call,day,raw,width,listing)

@st.cache_resource(max_entries=2,show_spinner=False)
def _accepted(version):
    # Keep a dated closing observation across the broker's pre-open reset.
    # It is never saved to KRX records and cannot cross credential versions.
    return {}

def risk_preview(cfg,day,merged,raw,cards):
    from dashboard_quality import saved
    from scripts.kis_breadth import adr_preview,FAILED,CODES
    from market_regime import classify_environment
    from scripts.market_watch import evaluate
    today=datetime.now(KST).date()
    width=saved('pulse_breadth')
    if sorted(merged)[-25:-1]!=sorted(width)[-24:]:
        st.caption('시장 폭과 일봉의 직전 24거래일이 달라 잠정 시장 환경 판정을 보류합니다.')
        return
    listing={r['ticker']:r['market'] for r in saved('kr_flow').get('top200',[])}
    cache=_accepted(cfg[-1])
    key=(day,tuple((r['bstp_nmix_prpr'],r['acml_vol']) for m in CODES for r in raw[m] if r.get('stck_bsop_date')==day.replace('-','')))
    if key in cache:
        counts,issues=cache[key]
    else:
        try:
            counts,issues=_observed(cfg[-1],day,raw,width,listing,cfg)
        except FAILED:
            counts={m:[None]*5 for m in CODES}
            issues={m:'등락 수 대조 대기' for m in CODES}
        if all(v[0] is not None for v in counts.values()) and (today.isoformat()>day or datetime.now(KST).hour>=18):
            if len(cache)>8:cache.clear()
            cache[key]=counts,issues
    st.session_state['_preview_counts']=counts
    series={**width,day:counts}
    adr=adr_preview(merged,series,day)
    states={m:card[0] for m,card in zip(CODES,cards)}
    audits={m:card[1] for m,card in zip(CODES,cards)}
    detail=[]
    _lights=[]
    _lines=[]
    for m in CODES:
        try:r=evaluate(m,merged,series,audits[m],day,today,preview=True)
        except FAILED:
            _lines.append(m+' · 매도 압력 및 거래일 확인 대기')
            continue
        _dot={'급락 발생':'🔴','경계':'🔴','주의':'🟠'}.get(r['level'],'🟢')
        _lights.append(f"{_dot} {m} {r['level']}")
        _lines.append(f"{m} 하루 {r['move']:+.2f}% · 20일 고점 대비 {r['draw']:+.2f}%")
        if counts[m][0] is not None:
            u,l,f=counts[m][:3]
            _lines.append(f'{m} 상승 {u:,} · 하락 {l:,} · 보합 {f:,}')
        missing=[name for name,flag,*_ in r['evidence'] if flag is None]
        checked=4-len(missing)
        _lines.append(f"{m} 확인 {checked}/4 · "+(' · '.join(r['hits']) if r['hits'] else '확인된 조건 중 해당 없음'))
        if missing:col.caption('미확인 · '+' · '.join(missing))
        for name,flag,value,rule in r['evidence']:
            detail.append(dict(시장=m,조건=name,판정='미확인' if flag is None else '해당' if flag else '미해당',관측값=value,기준=rule))
    st.markdown('**급락 위험 · 한투 잠정**')
    st.markdown('　·　'.join(_lights))
    with st.expander('잠정 수치 상세'):
        for _l in _lines:st.caption(_l)
        if issues:st.caption(' · '.join(f'{m} {msg}' for m,msg in issues.items()))
    if detail:
        with st.expander('잠정 위험 조건과 계산 근거'):
            import pandas as pd
            df=pd.DataFrame(detail)
            st.dataframe(df,hide_index=True,width='stretch')
            st.download_button('잠정 위험 조건 CSV',df.to_csv(index=False).encode('utf-8-sig'),f'kis_watch_{day}.csv','text/csv',key='kis_watch_csv',on_click='ignore')
    note('KRX 확정 자료가 들어오면 자동으로 전환됩니다. 잠정값은 판정 이력과 추천 현금 비중에 반영하지 않습니다.')
