"""KRX investor tables are kept only in the active Streamlit session."""
import csv
import pandas as pd
import streamlit as st
from dashboard_notes import note
from krx_market_csv import ACTORS, MARKETS, UNITS, bundle


def current(day):
    obj=st.session_state.get('krx_markets') or {}
    return obj.get('markets',{}) if day and obj.get('date')==day else {}


def show_market_import(day):
    from market_brief_ui import snapshot
    dates = sorted({day} | {row[0] for row in snapshot().values() if row and row[0]>=day},reverse=True)
    with st.expander('현물·선물 거래실적 개별 연결'):
        if len(dates)>1:
            day=st.selectbox('거래실적 기준일',dates,key='market_file_date')
        st.caption(f'{day} 거래실적')
        st.markdown('[KRX 정보데이터시스템](https://data.krx.co.kr/)에서 **기본 통계 → 주식 또는 파생상품 → 거래실적 → 투자자별 거래실적**을 선택하세요.')
        st.caption('하루의 기간 합계 CSV를 시장별로 선택하세요. 거래대금 매도·매수·순매수 열과 외국인·기관합계·개인 행이 필요합니다. 선물은 거래량 3개 열도 필요합니다.')
        st.caption('원본에 날짜·시장·단위가 없을 수 있어 직접 확인이 필요합니다. 적용하면 이전 묶음을 교체하며 이 세션에서만 사용합니다.')
        if current(day) and st.button('시장 수급 지우기'):
            del st.session_state['krx_markets']
            st.rerun()
        with st.form('krx_markets_'+day,clear_on_submit=False):
            files={m:st.file_uploader(m+' 거래실적',type=['csv'],key='market_csv_'+m+day) for m in MARKETS}
            unit=st.selectbox('모든 파일의 거래대금 단위',list(UNITS),index=None,placeholder='원본의 금액 단위 선택')
            ok=st.checkbox(f'{day} 하루의 KRX 자료이며 시장과 금액 단위, 선물 수량 단위(계약)를 확인했습니다.')
            if st.form_submit_button('시장 수급 적용'):
                if not ok or not unit:
                    st.warning('금액 단위와 거래일 확인이 필요합니다.')
                else:
                    try:
                        obj=bundle(day,{m:f.getvalue() for m,f in files.items() if f},unit)
                    except (ValueError,csv.Error) as exc:
                        st.error(f'적용하지 않았습니다. {exc}')
                    else:
                        st.session_state['krx_markets']=obj
                        st.rerun()


def show_market_values(day):
    day=(st.session_state.get('krx_markets') or {}).get('date') or day
    markets=current(day)
    if not markets:return False
    rows=[]
    for market in MARKETS:
        if market not in markets:continue
        rec=markets[market]
        for actor in ACTORS:
            item=rec[actor]
            rows.append({'시장':market,'투자자':actor,'순매수(억원)':item['net']/1e8,'선물 순매수(계약)':item.get('contracts')})
    st.markdown('**투자자별 순매수**')
    note(f'{day} · KRX CSV · 기타외국인 제외 · 선물 거래대금은 현물에 합산하지 않습니다.', short=f'{day} · KRX CSV · 기타외국인 제외')
    if all(m in markets for m in MARKETS[:2]):
        for c,a in zip(st.columns(3),ACTORS):
            value=sum(markets[m][a]['net'] for m in MARKETS[:2])
            c.metric('현물 합계 · '+a,f'{value/1e8:+,.2f}억')
    df=pd.DataFrame(rows)
    df['선물 순매수(계약)']=df['선물 순매수(계약)'].astype('Int64')
    st.dataframe(df,hide_index=True,width='stretch')
    st.download_button('시장 수급 CSV',df.to_csv(index=False).encode('utf-8-sig'),f'krx_investors_{day}.csv','text/csv',key='krx_market_export')
    return True
