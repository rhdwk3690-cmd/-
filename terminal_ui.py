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
    st.caption('거래대금 기준일과 다른 자료, 4일 초과 자료(금투협 5일), 수집 대기, 분기 비교 누락 및 비공식 자료를 표시합니다. 휴장일을 포함합니다.')
    if len(problems):
        for _,r in problems.iterrows():
            st.write(f"**{r['자료']}**　{r['상태']} · {r['기준일']}")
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
    with st.container(horizontal=True,vertical_alignment='center',key='desk_head',gap='small'):
        with st.container(key='desk_menu',width='content'):
            with st.popover('메뉴',icon=':material/menu:'):
                for group,links in groups.items():
                    st.caption(group)
                    for link in links:
                        st.page_link(link,label=link.title,icon=link.icon)
        with st.container(key='desk_title'):
            st.html(f'<h1 class="desk-title">{escape(page.title)}</h1>')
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
    <div class="desk-line {tone}">
    <div><div class="desk-number">{s['close']:,.2f}</div><b class="desk-delta">{s['pct']:+.2f}%</b></div>
    {sparkline(frame)}</div>
    <div class="desk-line desk-trend"><span>단기 <b style="color:{short[1]}">{short[0]}</b></span>
    <span>장기 <b style="color:{long[1]}">{long[0]}</b></span>
    <span>20일선 {s['ma20']:,.0f}</span><span>200일선 {s['ma200']:,.0f}</span></div>
    <div class="desk-line desk-foot"><b>{escape(status)}</b><span>{escape(detail)}</span></div></section>"""


def price_gauge(score,zone,fulfilled):
    colors=['#ff868c','#f5ad69','#f5d779','#7dd5bf','#41d9ab']
    labels=['매우 약세','약세','중립','양호','강세']
    segments=''.join(f'<span style="--tone:{c}">{label}</span>' for c,label in zip(colors,labels))
    st.html(f"""<section class="desk-gauge">
    <div><b>가격 추세　{zone}</b><div>이동평균 조건 {fulfilled}/8 충족</div></div>
    <div class="desk-track"><i style="left:{max(1,min(99,score))}%"></i>{segments}</div>
    <div class="desk-score"><b>{score}</b> / 100</div></section>""")
