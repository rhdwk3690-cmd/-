"""One live KIS pair with a separately dated, immutable close per market."""
from datetime import datetime

import streamlit as st
from html import escape
from dashboard_quality import saved
from kis_ui import _feed, config, granted, lock
from scripts.kis_quotes import KST, market_window, pending_trend, provisional_adr

MARKETS = ('KOSPI', 'KOSDAQ')


def sparkline(frame, current=None, intraday=None):
    values=list(intraday) if intraday else frame['Close'].tail(2).tolist()
    if len(values)<2: return ''
    label='당일 · 가운데=어제 종가'
    description='어제 종가 대비 당일'
    if current is not None:
        values=values[1:]+[current]
        label='19일 + 장중'
        description='직전 19거래일 종가와 현재 지수'
    # Center the chart on yesterday's close so today reads above/below it.
    center=values[0] if intraday else values[-2]
    span=max(abs(v-center) for v in values) or 1
    low,high=center-span,center+span
    points=[(i*100/(len(values)-1),92-(v-low)*84/(high-low)) for i,v in enumerate(values)]
    upper=','.join(f'{x:.3f}% {y:.3f}%' for x,y in points)
    lower=','.join(f'{x:.3f}% {y+5:.3f}%' for x,y in reversed(points))
    return (f'<div class="desk-spark"><div class="mini-plot" role="img" aria-label="{description}">'
            f'<i style="clip-path:polygon({upper},100% 100%,0% 100%);opacity:.12"></i>'
            f'<i style="clip-path:polygon({upper},{lower})"></i>'
            f'<span style="position:absolute;left:0;right:0;top:50%;border-top:1px dashed rgba(255,255,255,.45)"></span>'
            f'<b style="top:{points[-1][1]+2.5:.3f}%"></b></div>'
            f'<small>{label}</small></div>')



def brief_pair(states, tag=None, snap=None):
    cards=[]
    for i, key in enumerate(MARKETS):
        label = ('코스피','코스닥')[i]
        state = states.get(key)
        if snap:
            q = snap.indices[i]
            price,change = q.price,q.change
            stamp = f'한투 {snap.received:%m/%d %H:%M:%S}'
            warning = '<small class="mb-warn">하락 종목 우세</small>' if q.divergence else ''
        elif state:
            price,change = state['close'],state['pct']
            stamp = f"{tag or 'KRX'} {state['date']:%m/%d}"
            warning = ''
        else:
            cards.append(f'<section class="desk-index"><strong>{label}</strong><p>자료 대기</p></section>')
            continue
        tone = 'up' if change>0 else 'down' if change<0 else ''
        live = ' pair-live' if snap else ''
        cards.append(f'<section class="desk-index{live}"><strong>{label}</strong>'
                     f'<div class="mb-price">{price:,.2f}</div><b class="{tone}">{change:+.2f}%</b>'
                     f'<small>{escape(stamp)}</small>{warning}</section>')
    return '<div class="mb-pair">'+''.join(cards)+'</div>'


def signal_footer(audit):
    status='판정 보류'
    detail='독립 검산 보류 · '+str(audit.get('reason','자료 부족'))[:85]
    if audit.get('status')=='verified':
        status=str(audit['market_status'])
        ftd=audit['ftd'][5:].replace('-','/') if audit['ftd'] else '없음'
        detail=f'DD {audit["dd_count"]}회　FTD {ftd}'
    return f'<div class="desk-line desk-foot"><b>{escape(status)}</b><span>{escape(detail)}</span></div>'


def index_card(name,s,frame,audit,tag=None,counts=None,intraday=None):
    title={'KOSPI':'코스피','KOSDAQ':'코스닥'}[name]
    if s is None:
        return f'<section class="desk-index"><strong>{title}</strong><p>지수 자료 확인 대기</p></section>'
    tone='gain' if s['pct']>0 else 'loss' if s['pct']<0 else 'flat'
    short,long=s['short'],s['long']
    return f"""<section class="desk-index">
    <div class="desk-line"><strong>{title} <small>{name}</small></strong><time>{tag or format(s['date'],'%Y.%m.%d')}</time></div>
    <div class="desk-line desk-quote {tone}">
    <div class="desk-value"><div class="desk-number">{s['close']:,.2f}</div><b class="desk-delta">{s['pct']:+.2f}%</b><span>{signal_footer(audit)}</span></div>
</div>
    <div class="desk-line desk-trend"><span>단기 <b style="color:{short[1]}">{short[0]}</b>　장기 <b style="color:{long[1]}">{long[0]}</b></span>
    <span>20일선 {s['ma20']:,.0f}　200일선 {s['ma200']:,.0f}</span></div>
    {f'<div class="desk-line"><span>상승 <b style="color:#ff6b6b">{counts[0]:,}</b>　보합 <b>{counts[2]:,}</b>　하락 <b style="color:#5b8cff">{counts[1]:,}</b></span></div>' if counts and counts[0] is not None else ''}
    </section>"""


def current(snap, now):
    return bool(snap and len(snap.indices)==2 and snap.sessions
                and snap.sessions[-1]==now.date().isoformat()
                and market_window(now) and market_window(snap.received)
                and snap.received.date()==now.date()
                and 0 <= (now-snap.received).total_seconds() <= 20)


def settled(states, frames, audits, tag=None, counts=None, intraday=None, *, inline_flows=True):
    tiles = [index_card(m,states.get(m),frames.get(m),audits.get(m,{}),tag=tag,counts=(counts or {}).get(m),intraday=(intraday or {}).get(m)) for m in MARKETS]
    st.html(brief_pair(states,tag))
    with st.expander('지수 상세 · 추세와 등락'):
        st.html('<div class="desk-pair">'+''.join(tiles)+'</div>')
    if inline_flows:
        # Standalone callers do not have the dedicated flows tab.
        from market_brief_ui import foreign_summary
        foreign_summary()


def card(market, quote, trend, state, frame, audit):
    title = '코스피' if market=='KOSPI' else '코스닥'
    tone = 'gain' if quote.change>0 else 'loss' if quote.change<0 else 'flat'
    plot = averages = warning = ''
    if trend:
        m20,m50,m200,score = trend
        plot = sparkline(frame,quote.price)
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
                 f'{signal_footer(audit)}</div>')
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
        settled(states,frames,audits,inline_flows=False)
        return
    sharp=[f'{m} {q.change:+.2f}%' for m,q in zip(MARKETS,snap.indices) if abs(q.change)>=2]
    if sharp:
        st.warning('장중 급변 · '+' · '.join(sharp)+' — 아래 전일 마감 기준 판정과 크게 어긋날 수 있습니다. 판정보다 장중 흐름을 먼저 보세요.')
    st.html(brief_pair(states,snap=snap))
    with st.expander('장중 상세 · 등락과 추세'):
        st.html(combined(snap,states,frames,audits,saved('krx_indices'),saved('pulse_breadth')))
