"""Scoped to one session. A trusted private install may opt in to a mounted file inbox."""
import csv
from hashlib import sha256
import os
import streamlit as st
from dashboard_notes import note
from krx_inbox import ROLES, MARKETS, UNITS, compile_files, suggest, read_private_delivery

def sync(rank):
    day=rank.get('date')
    for key in ('krx_markets','krx_import'):
        obj=st.session_state.get(key)
        # A verified market file may precede publication of the TOP200 ranking.
        if key=='krx_markets' and obj and day and (obj.get('date') or '')>day:
            continue
        if obj and obj.get('date')!=day:
            st.session_state.pop(key,None)
    if not day or os.getenv('KRX_PRIVATE_DELIVERY')!='enabled':return
    try:
        incoming=read_private_delivery(os.getenv('KRX_INBOX',''),rank,os.getenv('KRX_MARKET_UNIT',''))
        for key,value in incoming.items():
            old=st.session_state.get(key) or {}
            if not old or old.get('inbox'):
                st.session_state[key]=dict(value,inbox=True)
        st.session_state['krx_delivery_status']='수신 확인' if incoming else '수신 대기'
    except (OSError, KeyError, ValueError, csv.Error, TypeError):
        st.session_state['krx_delivery_status']='검증 보류 · 기존 확인 자료 유지'


def connections(rank):
    day=rank['date']
    st.markdown('#### 한국거래소 투자자별 수급')
    st.caption(f'{day} 하루 기준 · KRX 거래분만 사용 · 현물과 선물을 별도 집계')
    if st.session_state.pop('krx_applied',None)==day:
        st.success('검증을 통과해 현재 세션의 관련 화면에 적용했습니다.')
    from krx_market_ui import current
    connected=list(current(day))
    stock=st.session_state.get('krx_import') or {}
    if stock.get('date')==day:
        connected.append(f"종목 {stock['complete_codes']}/200")
    if connected:st.caption('연결됨 · '+' · '.join(connected))
    cols=st.columns(3)
    base='https://data.krx.co.kr/contents/MDC/MDI/outerLoader/index.cmd?screenId=MDCSTAT'
    for col,(name,url) in zip(cols,[('현물 거래실적',base+'022'), ('종목별 순매수',base+'024'),('파생상품 통계','https://data.krx.co.kr/')]):
        col.link_button(name,url,width='stretch')
    if os.getenv('KRX_PRIVATE_DELIVERY')=='enabled':
        st.caption('KRX 전용 수신 폴더 · '+st.session_state.get('krx_delivery_status','확인 대기'))
    else:
        note('현재 KRX 일별 시세 API에는 투자자별 금액이 없습니다. 원본 CSV를 한 번에 선택하면 이 세션의 관련 화면에 적용됩니다.')
    with st.expander('KRX 원본 한 번에 연결 · 최대 6개'):
        st.caption('현물은 코스피·코스닥, 선물은 파생상품 → 거래실적 → 투자자별 거래실적에서 코스피200 선물을 선택하세요. 기간 합계 표를 사용합니다.')
        st.caption('종목별은 전체 시장 외국인·기관합계 두 파일이 필요합니다. 개인은 선택입니다. 모든 종목 파일은 원 단위로 내려받으세요.')
        st.caption('외국인은 기타외국인을 제외한 단독 항목을 선택하세요. 날짜·단위 열이 없는 파일은 직접 확인이 필요합니다. 적용 시 선택한 자료 유형(시장 또는 종목)의 기존 묶음을 교체합니다.')
        files=st.file_uploader('KRX 원본 CSV 묶음',type=['csv'],accept_multiple_files=True,key='krx_multi_'+day)
        if not files:return
        if len(files)>6 or any(f.size>5_000_000 for f in files):
            st.warning('파일은 최대 6개, 각각 5MB까지 가능합니다.')
            return
        choices={}
        try:
            for i,f in enumerate(files):
                role=suggest(f.name,day)
                choice=st.selectbox(f.name,ROLES,index=ROLES.index(role) if role else None,
                                    placeholder='시장 또는 투자자 선택',key=f'krx_role_{day}_{i}_{f.file_id}')
                if choice:
                    if choice in choices:raise ValueError('같은 시장 또는 투자자가 두 번 선택됐습니다.')
                    choices[choice]=f.getvalue()
        except ValueError as e:
            st.warning(str(e))
            return
        has_market=bool(set(MARKETS)&set(choices))
        unit=st.selectbox('현물·선물 표의 공통 거래대금 단위',list(UNITS),index=None,placeholder='원본 단위 선택',key='krx_bulk_unit') if has_market else '원'
        token=sha256(repr(([f.file_id for f in files],tuple(choices),unit)).encode()).hexdigest()
        confirmed=st.checkbox(f'{day} KRX 원본이며 시장·투자자·금액 단위와 선물 수량(계약)을 확인했습니다.',key='krx_confirm_'+day+token)
        if st.button('검증 후 모든 화면에 적용',key='krx_submit_'+day,disabled=not confirmed or not unit or len(choices)!=len(files)):
            try:
                values=compile_files(rank,choices,unit)
            except (ValueError,csv.Error) as exc:
                st.error(f'적용 보류 · {exc}')
            else:
                st.session_state.update(values)
                st.session_state['krx_applied']=day
                st.rerun()
