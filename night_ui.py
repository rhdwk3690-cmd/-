import csv
from datetime import datetime
from pathlib import Path
import os
import streamlit as st
from dashboard_notes import note
from scripts.night_quote import parse,status,KST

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
        note('KRX 실시간 자동 수신 미연결 · 야간 체결 CSV로 확인할 수 있습니다.', short='KRX 실시간 미연결')

    @st.fragment(run_every=60 if configured() or st.session_state.get("night_manual") else None)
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
        if not rows:
            note('확인된 야간 체결가 없음 · 일반 거래시간 18:00~다음 날 06:00 KST · 휴장 및 특별 일정 제외', short='야간 체결가 미확인')
        else:
            item=rows[-1]
            ref=item['reference']
            change=f"{100*(item['price']/ref-1):+.2f}% · 기준가 대비" if ref else None
            source='사용자 제공 CSV' if st.session_state.get('night_manual') else '비공개 수신 파일'
            st.metric(f"{item['month'][:4]}년 {item['month'][4:]}월물 · {status(item,now)}",f"{item['price']:,.2f}p",change)
            st.caption(f"{item['stamp']:%Y-%m-%d %H:%M:%S} KST 체결 · {source} · 실시간 여부 미확인")
            if len(rows)>1:
                import pandas as pd
                st.line_chart(pd.DataFrame({'체결가':[x['price'] for x in rows]},index=[x['stamp'].replace(tzinfo=None) for x in rows]),height=165)
    quote()
    a,b=st.columns(2)
    a.link_button('KRX 파생상품 통계 ↗','https://data.krx.co.kr/contents/MDC/EASY/main/MDCEASY011.jsp',width='stretch')
    b.link_button('KRX 상품 명세 ↗','https://www.krx.co.kr/contents/OPN/01/01040201/OPN01040201.jsp',width='stretch')
    with st.expander('야간 체결 파일 연결'):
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
