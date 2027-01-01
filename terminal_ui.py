"""Shared navigation, source checks and self-contained KRX mini charts."""
from html import escape
from pathlib import Path
import streamlit as st
from dashboard_notes import notes_toggle


def theme():
    css = Path(__file__).with_name('terminal.css').read_text(encoding='utf-8')
    st.html('<style>'+css+'</style>')


from dashboard_quality import needs_check

@st.dialog('자료 기준일과 출처', width='large')
def sources(table):
    problems=table[needs_check(table)]
    active=table[needs_check(table) | table['상태'].eq('확인')]
    st.caption('KRX는 오전 8시부터 직전 거래일 자료를 확인합니다. 주말·등록 휴장일을 반영하며 선택 CSV와 보관 자료는 점검 건수에서 제외합니다.')
    if len(problems):
        st.write(f"**{len(active)}개 중 {len(active)-len(problems)}개 확인** · 점검할 자료 {len(problems)}개")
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
        n=int(needs_check(table).sum())
    except (TypeError,KeyError,ValueError,AttributeError,OSError):
        table=None
    # Use Streamlit links to retain the session (filters, in-memory portfolio).
    notes_toggle(st.sidebar, "sidebar")
    shortcuts = ('시장 신호','종목 분석','리포트','계좌 방어','연구실')
    links_by_title = {p.title:p for group in groups.values() for p in group}
    with st.container(horizontal=True,key='desk_dock',gap=None):
        for title, short in zip(shortcuts, ('시장','종목','리포트','방어','연구실')):
            if title in links_by_title:
                link=links_by_title[title]
                key='dock_current' if page.title==title else None
                with st.container(key=key):
                    st.page_link(link,label=short,icon=link.icon,width='stretch')
    with st.container(horizontal=True,vertical_alignment='center',key='desk_head',gap='small'):
        with st.container(key='desk_menu',width='content'):
            # Mount a fresh menu on navigation so an open overlay never covers
            # the destination. Toggling explanations keeps the same menu.
            with st.container(key=f'desk_section_{page.title}',width='content'):
                with st.popover('메뉴',icon=':material/menu:'):
                    notes_toggle(st, "menu")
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
    label={'ETF 분석':'ETF','TOP 200':'거래대금 TOP200','계좌 방어':'계좌 방어',
           '종목 발굴':'종목 발굴','자금 흐름':'거래대금 TOP200','종목 분석':'거래대금 TOP200'}.get(page.title)
    if label and table is not None:
        for row in table.loc[table['자료']==label].to_dict('records'):
            dot = {'확인': '🟢', '마감 대기': '🟡', '지연': '🔴', '기준일 다름': '🟠'}.get(row['상태'], '⚪')
            st.caption(f"{dot} {label} · {row['기준일']} 기준 · {row['상태']}")


def price_gauge(score,zone,fulfilled):
    colors=['#ff868c','#f5ad69','#f5d779','#7dd5bf','#41d9ab']
    labels=['매우 약세','약세','중립','양호','강세']
    segments=''.join(f'<span style="--tone:{c}">{label}</span>' for c,label in zip(colors,labels))
    st.html(f"""<section class="desk-gauge">
    <div><b>가격 추세　{zone}</b><div>이동평균 조건 {fulfilled}/8 충족</div></div>
    <div class="desk-track"><i style="left:{max(1,min(99,score))}%"></i>{segments}</div>
    <div class="desk-score"><b>{score}</b> / 100</div></section>""")
