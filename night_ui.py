import csv
from datetime import datetime
from pathlib import Path
import os
import streamlit as st
from dashboard_notes import note
from scripts.night_quote import parse,status,KST
from scripts.kis_night import NightBook, request, session_end
from kis_ui import config, granted, _feed


@st.cache_resource(show_spinner=False, max_entries=1)
def night_book(version):
    return NightBook()


def automatic(now):
    cfg = config()
    if not granted(cfg):
        return [], '한투 시세 접근 대기' if cfg else '한투 연결 대기'
    def call(query):
        return request(_feed(cfg[-1]), cfg[0], cfg[1], query)
    return night_book(cfg[-1]).read(call, now)


def night_status(item, now):
    end = session_end(item['start'])
    if now >= end:
        return '종료 회차' if (end-item['stamp']).total_seconds() <= 600 else '과거 분봉'
    return '10분 초과 지연' if (now-item['stamp']).total_seconds() > 600 else '야간 1분봉'


def configured():
    return os.getenv('KRX_PRIVATE_DELIVERY')=='enabled' and bool(os.getenv('KRX_NIGHT_FILE'))

def private_rows(now):
    path=Path(os.environ['KRX_NIGHT_FILE'])
    if not path.is_absolute() or path.is_symlink() or not path.is_file():raise ValueError()
    with path.open('rb') as f:return parse(f.read(500001),now)

def current():
    return st.session_state.get('night_manual') or st.session_state.get('night_private') or []

def render():
    st.subheader('코스피200 야간선물')
    if not configured():
        st.session_state.pop('night_private',None)

    @st.fragment(run_every=60)
    def quote():
        now=datetime.now(KST)
        if configured() and not st.session_state.get('night_manual'):
            try:
                incoming=private_rows(now)
                if current() and incoming[-1]['stamp']<current()[-1]['stamp']:raise ValueError()
                st.session_state['night_private']=incoming
            except (OSError,ValueError,csv.Error):
                st.warning('야간 수신 파일 검증 보류 · 새 가격 미적용')
        rows=current()
        broker = not rows
        if broker:
            rows, issue = automatic(now)
            if issue:
                st.caption(issue + (' · 이전 수신값' if rows else ''))
        if not rows:
            note('야간선물 거래시간 18:00~다음 날 06:00 KST · 휴장 및 특별 일정 제외')
            return
        item=rows[-1]
        ref=item['reference']
        if broker:
            label=night_status(item,now)
            source='한투 · 1분봉'
            basis='전일 종가'
        else:
            label=status(item,now)
            source='사용자 제공 CSV' if st.session_state.get('night_manual') else '비공개 수신 파일'
            basis='기준가'
        change=f"{100*(item['price']/ref-1):+.2f}% · {basis} 대비" if ref else None
        st.metric(f"{item['month'][:4]}년 {item['month'][4:]}월물 · {label}",f"{item['price']:,.2f}p",change)
        st.caption(f"{item['stamp']:%Y-%m-%d %H:%M:%S} KST · {source}")
        if len(rows)>1:
            import plotly.graph_objects as go
            prices=[x['price'] for x in rows]
            lo,hi=min(prices),max(prices)
            pad=max((hi-lo)*0.15,0.5)
            fig=go.Figure(go.Scatter(x=[x['stamp'].replace(tzinfo=None) for x in rows],y=prices,
                                     mode='lines',line=dict(color='#f4bd62',width=2)))
            fig.update_layout(height=165,margin=dict(l=8,r=8,t=8,b=8),
                              yaxis=dict(range=[lo-pad,hi+pad],title='가격'),
                              paper_bgcolor='#101a28',plot_bgcolor='#101a28',
                              font=dict(color='#e5edf6'))
            st.plotly_chart(fig,use_container_width=True,config={'scrollZoom':False,'displayModeBar':False})
    quote()
    st.link_button('야간선물 차트 ↗','https://sonmul.co.kr/',width='stretch')
    with st.expander('야간 체결 파일 연결'):
        a,b=st.columns(2)
        a.link_button('KRX 파생상품 통계 ↗','https://data.krx.co.kr/contents/MDC/EASY/main/MDCEASY011.jsp',width='stretch')
        b.link_button('KRX 상품 명세 ↗','https://www.krx.co.kr/contents/OPN/01/01040201/OPN01040201.jsp',width='stretch')
        st.caption('이용 권한이 있는 자료를 아래 서식으로 정리해 현재 세션에서만 확인하세요. 파일 출처와 휴장일, 만기 변경 일정은 직접 확인해야 합니다.')
        st.caption('한 결제월(YYYYMM), 한 야간 회차만 사용합니다. 체결시각은 실제 달력 날짜와 한국 시각(YYYY-MM-DD HH:MM:SS), 기준가격은 같은 월물의 직전 정산가입니다. 기준가격이 없으면 비워 두세요.')
        st.download_button('빈 CSV 양식','출처,시장구분,상품명,결제월,체결시각,체결가,기준가격\n'.encode('utf-8-sig'),'krx_night.csv','text/csv')
        st.caption('앞 세 열은 KRX, 야간, 코스피200선물 순으로 입력하세요. 정규장 가격과 스프레드는 제외합니다.')
        with st.form('night_upload',clear_on_submit=True):
            f=st.file_uploader('코스피200 야간 체결 CSV',type=['csv'])
            if st.form_submit_button('야간 자료 적용'):
                try:
                    if not f or f.size>500000:raise ValueError('500KB 이하 CSV를 선택하세요.')
                    items=parse(f.getvalue(),datetime.now(KST))
                except (csv.Error,ValueError):
                    st.warning('기존 자료 유지 · 양식과 체결시각, 만기월, 야간 구분, 0.05p 단위를 확인하세요.')
                else:
                    st.session_state['night_manual']=items
                    st.rerun()
        if st.session_state.get('night_manual') and st.button('야간 파일 해제'):
            del st.session_state['night_manual']
            st.rerun()
