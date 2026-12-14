"""Shared navigation, source checks and self-contained KRX mini charts."""
from html import escape
from pathlib import Path
import streamlit as st


def theme():
    css = Path(__file__).with_name('terminal.css').read_text(encoding='utf-8')
    st.html('<style>'+css+'</style>')


@st.dialog('자료 기준일과 출처', width='large')
def sources(table):
    problems=table[table['상태']!='확인']
    st.caption('시세는 4일, 금투협은 5일을 넘기면 지연으로 표시합니다. 휴장일도 포함합니다. 공표일 차이와 파일 대기는 수집 오류와 구분합니다.')
    if len(problems):
        st.write(f"**{len(table)}개 중 {len(table)-len(problems)}개 확인** · 점검할 자료 {len(problems)}개")
        table=table.assign(_order=table['상태'].eq('확인')).sort_values('_order',kind='stable').drop(columns='_order')
        for state, rows in problems.groupby('상태',sort=False):
            st.write(f"**{state}**　"+' · '.join(rows['자료'].astype(str)))
    else:
        st.success('현재 점검 대상이 없습니다.')
    st.dataframe(table,hide_index=True,width='stretch')
    st.download_button('자료 현황 CSV',table.to_csv(index=False).encode('utf-8-sig'),
                       'data_status.csv','text/csv',key='data_health',on_click='ignore')


def header(page, groups):
    from dashboard_quality import quality_rows
    try:
        table=quality_rows()
        n=int(table['상태'].ne('확인').sum())
    except (TypeError,KeyError,ValueError,AttributeError,OSError):
        table=None
    # Use Streamlit links to retain the session (filters, in-memory portfolio).
    shortcuts = ('시장 신호','TOP 200','종목분석','계좌 방어','전략 연구실')
    links_by_title = {p.title:p for group in groups.values() for p in group}
    with st.container(horizontal=True,key='desk_dock',gap=None):
        for title, short in zip(shortcuts, ('시장','TOP 200','종목','방어','연구실')):
            if title in links_by_title:
                link=links_by_title[title]
                key='dock_current' if page.title==title else None
                with st.container(key=key):
                    st.page_link(link,label=short,icon=link.icon,width='stretch')
    with st.container(horizontal=True,vertical_alignment='center',key='desk_head',gap='small'):
        with st.container(key='desk_menu',width='content'):
            with st.popover('메뉴',icon=':material/menu:'):
                for group,links in groups.items():
                    st.caption(group)
                    for link in links:
                        st.page_link(link,label=link.title,icon=link.icon)
        with st.container(key='desk_title'):
            group_name = next((g for g, items in groups.items() if any(p.title==page.title for p in items)), '')
            st.html(f'<div class="desk-path">광부 투자터미널 <span>/</span> {escape(group_name)}</div>'
                    f'<h1 class="desk-title">{escape(page.title)}</h1>')
        if page.title=='시장 신호':
            if st.button('',icon=':material/refresh:',key='miner_signal_refresh',help='저장된 KRX 지수 자료 다시 읽기'):
                st.session_state['refresh_indices']=True
        if table is not None:
            if st.button(f'자료 점검 {n}' if n else '자료 확인',icon=':material/database:',
                         key='desk_health',help='자료별 기준일, 수집 상태와 출처 보기'):
                sources(table)
        else:
            st.caption('자료 상태 미확인')


def sparkline(frame):
    values=frame['Close'].tail(20).tolist()
    if len(values)!=20: return ''
    low,high=min(values),max(values)
    # st.html strips inline SVG. Build a 2.5px line and fill from the same closes.
    points=[(i*100/19,50 if low==high else 92-(v-low)*84/(high-low)) for i,v in enumerate(values)]
    upper=','.join(f'{x:.3f}% {y:.3f}%' for x,y in points)
    lower=','.join(f'{x:.3f}% {y+5:.3f}%' for x,y in reversed(points))
    return (f'<div class="desk-spark"><div class="mini-plot" role="img" aria-label="최근 20거래일 종가">'
            f'<i style="clip-path:polygon({upper},100% 100%,0% 100%);opacity:.12"></i>'
            f'<i style="clip-path:polygon({upper},{lower})"></i>'
            f'<b style="top:{points[-1][1]+2.5:.3f}%"></b></div>'
            '<small>최근 20거래일</small></div>')


def index_card(name,s,frame,audit):
    title={'KOSPI':'코스피','KOSDAQ':'코스닥'}[name]
    if s is None:
        return f'<section class="desk-index"><strong>{title}</strong><p>지수 자료 확인 대기</p></section>'
    status='판정 보류'
    detail='독립 검산 보류 · '+str(audit.get('reason','자료 부족'))[:85]
    if audit.get('status')=='verified':
        status=str(audit['market_status'])
        ftd=audit['ftd'][5:].replace('-','/') if audit['ftd'] else '없음'
        detail=f'DD {audit["dd_count"]}회　FTD {ftd}'
    tone='gain' if s['pct']>0 else 'loss' if s['pct']<0 else 'flat'
    short,long=s['short'],s['long']
    return f"""<section class="desk-index">
    <div class="desk-line"><strong>{title} <small>{name}</small></strong><time>{s['date']:%Y.%m.%d}</time></div>
    <div class="desk-line desk-quote {tone}">
    <div class="desk-value"><div class="desk-number">{s['close']:,.2f}</div><b class="desk-delta">{s['pct']:+.2f}%</b></div>
    {sparkline(frame)}</div>
    <div class="desk-line desk-trend"><span>단기 <b style="color:{short[1]}">{short[0]}</b>　장기 <b style="color:{long[1]}">{long[0]}</b></span>
    <span>20일선 {s['ma20']:,.0f}　200일선 {s['ma200']:,.0f}</span></div>
    <div class="desk-line desk-foot"><b>{escape(status)}</b><span>{escape(detail)}</span></div></section>"""


def price_gauge(score,zone,fulfilled):
    colors=['#ff868c','#f5ad69','#f5d779','#7dd5bf','#41d9ab']
    labels=['매우 약세','약세','중립','양호','강세']
    segments=''.join(f'<span style="--tone:{c}">{label}</span>' for c,label in zip(colors,labels))
    st.html(f"""<section class="desk-gauge">
    <div><b>가격 추세　{zone}</b><div>이동평균 조건 {fulfilled}/8 충족</div></div>
    <div class="desk-track"><i style="left:{max(1,min(99,score))}%"></i>{segments}</div>
    <div class="desk-score"><b>{score}</b> / 100</div></section>""")


def signal_stamp():
    root = Path(__file__).with_name('data')
    try:
        return tuple((root/(key+'.json')).stat().st_mtime_ns for key in
                     ('krx_indices','pulse_breadth','kr_flow','kr_market_regime_journal'))
    except OSError:
        return None


@st.fragment(run_every=60)
def close_status(stamp):
    """Only watch the deployed files. No market API calls from viewers."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from dashboard_quality import saved
    if st.session_state.get('portal_snapshot'):
        return
    current = signal_stamp()
    if current and current != stamp:
        st.rerun()
    now = datetime.now(ZoneInfo('Asia/Seoul'))
    days = (max(saved('krx_indices'),default=None),max(saved('pulse_breadth'),default=None),
            saved('kr_flow').get('date'))
    if not all(days) or len(set(days)) != 1:
        st.caption('자료 갱신 대기 · 지수, 시장 폭, TOP 200의 기준일을 확인 중입니다.')
    elif now.weekday() < 5 and (now.hour, now.minute) >= (15,35) and days[0] < now.date().isoformat():
        st.caption(f'KRX {days[0]} 기준 · 오늘 마감 자료 대기 중 (휴장일 포함) · 새 자료 자동 반영')
    else:
        st.caption(f'KRX {days[0]} 기준 · 평일 15시 35분부터 마감 자료 확인 · 새 자료 자동 반영')
