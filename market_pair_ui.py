"""One live KIS pair with a separately dated, immutable close per market."""
from datetime import datetime

import streamlit as st
import terminal_ui as desk
from dashboard_quality import saved
from kis_ui import _feed, config, granted, lock
from scripts.kis_quotes import KST, market_window, pending_trend, provisional_adr

MARKETS = ('KOSPI', 'KOSDAQ')


def current(snap, now):
    return bool(snap and len(snap.indices)==2 and snap.sessions
                and snap.sessions[-1]==now.date().isoformat()
                and market_window(now) and market_window(snap.received)
                and snap.received.date()==now.date()
                and 0 <= (now-snap.received).total_seconds() <= 20)


def settled(states, frames, audits):
    tiles = [desk.index_card(m,states.get(m),frames.get(m),audits.get(m,{})) for m in MARKETS]
    st.html('<div class="desk-pair">'+''.join(tiles)+'</div>')


def card(market, quote, trend, state, frame, audit):
    title = '코스피' if market=='KOSPI' else '코스닥'
    tone = 'gain' if quote.change>0 else 'loss' if quote.change<0 else 'flat'
    plot = averages = warning = ''
    if trend:
        m20,m50,m200,score = trend
        plot = desk.sparkline(frame,quote.price)
        averages = (f'<div class="pair-ma"><span>잠정 추세 <b>{score}/4</b></span>'
                    f'<span>20일 {m20:,.0f}</span><span>50일 {m50:,.0f}</span>'
                    f'<span>200일 {m200:,.0f}</span></div>')
    else:
        averages = '<div class="pair-ma">장중 추세 · 직전 종가 대조 대기</div>'
    if quote.divergence:
        warning = '<div class="pair-alert">지수 상승 중에도 하락 종목이 더 많아요.</div>'
    close = '<div class="pair-close">KRX 마감 자료 확인 대기</div>'
    if state is not None:
        short,long = state['short'],state['long']
        close = (f'<div class="pair-close"><div class="desk-line">'
                 f'<time>KRX {state["date"]:%m/%d} 종가</time>'
                 f'<span>{state["close"]:,.2f}　{state["pct"]:+.2f}%</span></div>'
                 f'<div class="desk-line desk-trend"><span>단기 <b style="color:{short[1]}">{short[0]}</b>　'
                 f'장기 <b style="color:{long[1]}">{long[0]}</b></span>'
                 f'<span>20일선 {state["ma20"]:,.0f}　200일선 {state["ma200"]:,.0f}</span></div>'
                 f'{desk.signal_footer(audit)}</div>')
    return f"""<section class="desk-index pair-live">
    <div class="desk-line"><strong>{title} <small>{market}</small></strong><span class="pair-tag">한투 장중</span></div>
    <div class="desk-line desk-quote {tone}">
    <div class="desk-value"><div class="desk-number">{quote.price:,.2f}</div><b class="desk-delta">{quote.change:+.2f}%</b></div>
    {plot}</div>
    <div class="pair-counts"><span>상승 <b>{quote.up:,}</b></span><span>보합 <b>{quote.flat:,}</b></span><span>하락 <b>{quote.down:,}</b></span></div>
    {warning}{averages}{close}</section>"""


def combined(snap, states, frames, audits, history, breadth):
    trend = pending_trend(snap,history)
    if trend and any(m not in frames or m not in states or
                     states[m]['date'].strftime('%Y-%m-%d') != max(history)
                     or frames[m].index[-1] != states[m]['date'] for m in MARKETS):
        trend = None
    adr = provisional_adr(snap,breadth)
    adr_text = f'{adr:.1f}%' if adr is not None else '보류'
    tiles = [card(m,snap.indices[i],trend[i] if trend else None,
                  states.get(m),frames.get(m),audits.get(m,{})) for i,m in enumerate(MARKETS)]
    return (f'<div class="pair-summary"><span>한투 {snap.received:%m/%d %H:%M:%S} 조회</span>'
            f'<span>장중 ADR20 추정 <b>{adr_text}</b></span></div>'
            '<div class="desk-pair">'+''.join(tiles)+'</div>')


@st.fragment(run_every=5)
def live_pair(states, frames, audits):
    cfg=config()
    if not granted(cfg) or not market_window(datetime.now(KST)) or st.session_state.get('portal_snapshot'):
        st.rerun()
        return
    refresh=False
    if cfg[2] is not None:
        with st.container(horizontal=True):
            refresh=st.button('다시 조회',key='kis_refresh')
            if st.button('잠금',key='kis_lock'):
                lock()
                st.rerun()
                return
        refresh=st.session_state.pop('_kis_first',False) or refresh
    snap,issue=_feed(cfg[-1]).get(cfg[0],cfg[1],refresh)
    if issue or not current(snap,datetime.now(KST)):
        st.caption('한투 장중 시세 대기 · '+(issue or '당일 지수 확인 중')+' · 아래는 KRX 마감 기준입니다.')
        settled(states,frames,audits)
        return
    st.html(combined(snap,states,frames,audits,saved('krx_indices'),saved('pulse_breadth')))
    st.caption('한국시간 · 5초마다 조회 시도 · 장중 ADR과 추세는 잠정치입니다. 시장 환경·DD·FTD·현금 비중은 확정 자료를 사용합니다.')
