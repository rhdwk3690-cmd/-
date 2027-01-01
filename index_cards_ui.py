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



def flow_line(name):
    # KIS only (Naver collection retired). Dated row, 억원.
    # Last received flow is persisted so a new session shows it (with its
    # receive time) instead of '수신 대기' while a fresh lookup runs.
    def render(rows, stamp=None):
        top=rows[0]
        def eok(v):
            c='#ff6b6b' if v>0 else '#5b8cff' if v<0 else 'inherit'
            return f'<b style="color:{c}">{v:+,.0f}억</b>'
        when=f' · {stamp:%H:%M} 수신' if stamp else ''
        return (f'<div class="desk-line"><span>수급 {top["기준일"][5:]} · 한투{when}　개인 {eok(top["개인"])}'
                f'<br>외국인 {eok(top["외국인"])}　기관 {eok(top["기관"])}</span></div>')
    cfg=config()
    error=''
    try:
        from kis_activity_ui import read
        # kis_activity.MARKETS keys are Korean; the card names are English.
        value=read('market',{'KOSPI':'코스피','KOSDAQ':'코스닥'}[name])
        if value:
            error=value[1] or ''
            if value[0]:
                rows,_,stamp=value[0]
                if cfg:
                    import kis_last_store as _store
                    _store.save_flow(cfg[-1], name, rows, stamp)
                return render(rows)
    except Exception as exc:
        error=str(exc) or type(exc).__name__
    if cfg:
        try:
            import kis_last_store as _store
            stored=_store.load_flow(cfg[-1], name)
            if stored:
                return render(stored[0], stored[1])
        except Exception:
            pass
    if error:
        return f'<div class="desk-line"><span>수급 · 한투 {escape(error)}</span></div>'
    return '<div class="desk-line"><span>수급 · 한투 조회 중</span></div>'

def futures_line(name):
    if name!='KOSPI':return ''
    try:
        from market_brief_ui import latest_futures
        row=latest_futures()
        if row:
            day,source,(foreign,institution,individual)=row
            def c(v):
                col='#ff6b6b' if v>0 else '#5b8cff' if v<0 else 'inherit'
                return f'<b style="color:{col}">{v:+,}계약</b>'
            return (f'<div class="desk-line"><span>선물 수급 {day[5:]} · {source}　개인 {c(individual)}'
                    f'<br>외국인 {c(foreign)}　기관 {c(institution)}</span></div>')
    except (KeyError,TypeError,ValueError,RuntimeError,OSError):
        pass
    return '<div class="desk-line"><span>코스피200 선물 수급 · 수신 대기</span></div>'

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
    <div class="desk-value"><div class="desk-number">{s['close']:,.2f}</div><b class="desk-delta">{s['pct']:+.2f}%</b></div>
</div>
    <div class="desk-line desk-trend"><span>단기 <b style="color:{short[1]}">{short[0]}</b>　장기 <b style="color:{long[1]}">{long[0]}</b></span>
    <span>20일선 {s['ma20']:,.0f}　200일선 {s['ma200']:,.0f}</span></div>
    {f'<div class="desk-line"><span>상승 <b style="color:#ff6b6b">{counts[0]:,}</b>　보합 <b>{counts[2]:,}</b>　하락 <b style="color:#5b8cff">{counts[1]:,}</b></span></div>' if counts and counts[0] is not None else ''}
    {signal_footer(audit)}
    {flow_line(name)}
    {futures_line(name)}</section>"""


def current(snap, now):
    return bool(snap and len(snap.indices)==2 and snap.sessions
                and snap.sessions[-1]==now.date().isoformat()
                and market_window(now) and market_window(snap.received)
                and snap.received.date()==now.date()
                and 0 <= (now-snap.received).total_seconds() <= 20)


def settled(states, frames, audits, tag=None, counts=None, intraday=None):
    tiles = [index_card(m,states.get(m),frames.get(m),audits.get(m,{}),tag=tag,counts=(counts or {}).get(m),intraday=(intraday or {}).get(m)) for m in MARKETS]
    st.html('<div class="desk-pair">'+''.join(tiles)+'</div>')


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
    close = ''
    if state is not None:
        short,long = state['short'],state['long']
        close = (f'<div class="pair-close">'
                 f'<div class="desk-line"><span>KRX {state["date"]:%m/%d} 종가</span><b>{state["close"]:,.2f}</b></div>'
                 f'<div class="desk-line desk-trend"><span>단기 <b style="color:{short[1]}">{short[0]}</b>　'
                 f'장기 <b style="color:{long[1]}">{long[0]}</b></span>'
                 f'<span>20일선 {state["ma20"]:,.0f}　200일선 {state["ma200"]:,.0f}</span></div>'
                 f'{signal_footer(audit)}</div>')
    return f"""<section class="desk-index pair-live">
    <div class="desk-line"><strong>{title} <small>{market}</small></strong><span class="pair-tag">한투 라이브</span></div>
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
    basis = ' · 19일 + 장중' if trend and adr is not None else ''
    tiles = [card(m,snap.indices[i],trend[i] if trend else None,
                  states.get(m),frames.get(m),audits.get(m,{})) for i,m in enumerate(MARKETS)]
    _day=snap.sessions[-1][5:] if snap.sessions else '거래일 미확인'
    return (f'<div class="pair-summary"><span>한투 라이브 · {_day} · {snap.received:%H:%M:%S} 수신</span>'
            f'<span>장중 ADR20 추정 <b>{adr_text}</b>{basis}</span></div>'
            '<div class="desk-pair">'+''.join(tiles)+'</div>')


def last_tiles(snap, issue=None):
    """Index tiles from the last received KIS snapshot (never KRX close)."""
    if not snap:
        st.caption('한투 시세 대기 · 수신값 없음')
        tiles = ''.join(
            f'<section class="desk-index"><strong>{title} <small>{m}</small></strong>'
            f'<p>한투 조회 중</p>{flow_line(m)}{futures_line(m)}</section>'
            for m, title in (('KOSPI', '코스피'), ('KOSDAQ', '코스닥')))
        st.html('<div class="desk-pair">' + tiles + '</div>')
        return
    day = snap.sessions[-1][5:] if snap.sessions else '거래일 미확인'
    tiles = []
    for m, title, q in zip(MARKETS, ('코스피', '코스닥'), snap.indices):
        tone = 'gain' if q.change > 0 else 'loss' if q.change < 0 else 'flat'
        tiles.append(
            f'<section class="desk-index">'
            f'<div class="desk-line"><strong>{title} <small>{m}</small></strong>'
            f'<time>한투 {day} · {snap.received:%H:%M:%S} 수신</time></div>'
            f'<div class="desk-line desk-quote {tone}"><div class="desk-value">'
            f'<div class="desk-number">{q.price:,.2f}</div>'
            f'<b class="desk-delta">{q.change:+.2f}%</b></div></div>'
            f'<div class="desk-line"><span>상승 <b style="color:#ff6b6b">{q.up:,}</b>　'
            f'보합 <b>{q.flat:,}</b>　하락 <b style="color:#5b8cff">{q.down:,}</b></span></div>'
            f'{flow_line(m)}{futures_line(m)}</section>')
    if issue:
        st.caption('한투 시세 대기 · 아래는 마지막 수신값입니다.')
    st.html('<div class="desk-pair">' + ''.join(tiles) + '</div>')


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
    import kis_last_store as _store
    if snap:
        _store.save_snapshot(cfg[-1], snap)
    else:
        snap=_store.load_snapshot(cfg[-1])
    if issue or not current(snap,datetime.now(KST)):
        last_tiles(snap, issue or '당일 지수 확인 중')
        return
    sharp=[f'{m} {q.change:+.2f}%' for m,q in zip(MARKETS,snap.indices) if abs(q.change)>=2]
    if sharp:
        st.warning('장중 급변 · '+' · '.join(sharp)+' — 아래 전일 마감 기준 판정과 크게 어긋날 수 있습니다. 판정보다 장중 흐름을 먼저 보세요.')
    st.html(combined(snap,states,frames,audits,saved('krx_indices'),saved('pulse_breadth')))
