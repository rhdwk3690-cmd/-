"""Market signal liquidity panel: official KOFIA FreeSIS date-aligned balances.

Only official KOFIA data is used for displayed cash and credit balances.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT=Path(__file__).resolve().parent
KOFIA=ROOT/'data'/'kr_kofia_liquidity.json'
SOURCE='KOFIA FreeSIS official statistics website (public read-only JSON)'


def read_official(path=KOFIA):
    if not path.is_file():
        return None,'금융투자협회 공식 통계 수집 파일이 아직 없습니다. GitHub Actions 수집을 확인하세요.'
    try:
        from kofia_runtime import current
        obj=current() if path==KOFIA else json.loads(path.read_text(encoding='utf-8'))
        if (obj.get('status')!='official_source_validated' or obj.get('source')!=SOURCE or
            obj.get('unit')!='KRW_million'):
            raise ValueError('공식 통계 출처 또는 단위 검증 실패')
        h=obj['history']
        if not isinstance(h,list) or len(h)<60:
            raise ValueError('최소 60거래일 공식 기록 필요')
        prev=None
        for row in h:
            d=date.fromisoformat(row['date'])
            if prev and d<=prev:
                raise ValueError('일별 기록 중복/역순')
            prev=d
            for key in ('deposit_million_krw','credit_million_krw'):
                if type(row.get(key)) is not int or row[key]<=0:
                    raise ValueError(f'{key}: 양의 백만원 단위 정수 필요')
        if h[-1]['date']!=obj.get('latest_date'):
            raise ValueError('최신 기준일과 기록 불일치')
        return (obj,h),None
    except (ValueError,TypeError,KeyError,OSError,json.JSONDecodeError) as exc:
        return None,f'금융투자협회 데이터 검증 실패: {exc}'


def make_frame(h):
    df=pd.DataFrame(h)
    df.index=pd.to_datetime(df.pop('date'))
    df.index.name='자료일'
    df['예탁금(조원)']=df['deposit_million_krw']/1_000_000
    df['신용융자(조원)']=df['credit_million_krw']/1_000_000
    df['신용/예탁(%)']=df['credit_million_krw']/df['deposit_million_krw']*100
    df['예탁금 오실레이터(%)']=(df['deposit_million_krw'].rolling(5).mean()/df['deposit_million_krw'].rolling(20).mean()-1)*100
    df['신용 오실레이터(%)']=(df['credit_million_krw'].rolling(5).mean()/df['credit_million_krw'].rolling(20).mean()-1)*100
    return df


def relative_position(series):
    if len(series)<60:
        return None
    last=series.iloc[-60:]
    if (last.index[-1]-last.index[0]).days>120 or last.max()==last.min():
        return None
    return (last.iloc[-1]-last.min())/(last.max()-last.min())*100


def render_kofia_liquidity():
    st.subheader('💰 증시 자금 | 금융투자협회 공식 예탁금·신용융자')
    import kofia_runtime
    if st.button('금투협 원본 대조',key='kofia_verify',help='서버 전체에서 한 시간에 한 번까지 원본을 다시 확인합니다.'):
        with st.spinner('금투협 예탁금과 신용융자를 확인하고 있습니다.'):
            kofia_runtime.check_if_needed([],manual=True)
        st.rerun()
    if kofia_runtime.status():
        st.caption(kofia_runtime.status())
    val,issue=read_official()
    if issue:
        st.warning(issue)
        st.info('공식 신용융자잔고가 확보되지 않으면 네이버 수치로 대체하지 않습니다. 금투협 원자료 확인 후 다시 시도해 주세요.')
        return
    obj,h=val
    df=make_frame(h)
    day=obj['latest_date']
    latest=df.iloc[-1]
    lag=(datetime.now(ZoneInfo('Asia/Seoul')).date()-date.fromisoformat(day)).days
    checked=str(obj.get('collected_at_kst','-'))[:16].replace('T',' ')
    st.caption(f'자료일 **{day}** · {len(df)}거래일 · 금투협 FreeSIS · 수집 {checked} KST')
    st.caption('투자자예탁금은 장내파생상품 거래예수금을 제외합니다. 신용융자는 유가증권시장과 코스닥시장의 합계입니다.')
    if lag>5:
        st.warning(f'공식 증시 자금 자료가 {lag}일 전 기준입니다. 당일 코스피·코스닥 지수와 기준일이 다릅니다.')
    if len(df)>=2:
        ddep=(df['deposit_million_krw'].iloc[-1]-df['deposit_million_krw'].iloc[-2])/1_000_000
        dcred=(df['credit_million_krw'].iloc[-1]-df['credit_million_krw'].iloc[-2])/1_000_000
    else:
        ddep=dcred=0
    a,b,c=st.columns(3)
    a.metric('공식 투자자예탁금',f'{latest["예탁금(조원)"]:.2f}조원',f'{ddep:+.3f}조원 / 전 거래자료 대비')
    b.metric('공식 신용융자잔고',f'{latest["신용융자(조원)"]:.2f}조원',f'{dcred:+.3f}조원 / 전 거래자료 대비')
    c.metric('공식 신용융자 / 예탁금',f'{latest["신용/예탁(%)"]:.2f}%')

    st.markdown('#### 공식 시계열 기반 자금 오실레이터')
    dep_osc=latest['예탁금 오실레이터(%)']
    cred_osc=latest['신용 오실레이터(%)']
    pos=relative_position(df['신용/예탁(%)'])
    x,y,z=st.columns(3)
    x.metric('예탁금 5일/20일 평균 괴리','자료 부족' if pd.isna(dep_osc) else f'{dep_osc:+.2f}%')
    y.metric('신용융자 5일/20일 평균 괴리','자료 부족' if pd.isna(cred_osc) else f'{cred_osc:+.2f}%')
    z.metric('신용/예탁 비율 60일 위치','자료 부족' if pos is None else f'{pos:.1f}/100')
    st.caption('오실레이터=(최근 5거래일 평균/최근 20거래일 평균-1)×100. 60일 위치는 기간 내 최저 0, 최고 100. 매매 신호 또는 권장 주식비중이 아닙니다.')

    view=df.tail(120)
    fig=go.Figure()
    fig.add_scatter(x=view.index,y=view['예탁금(조원)'],name='공식 예탁금',mode='lines')
    fig.add_scatter(x=view.index,y=view['신용융자(조원)'],name='공식 신용융자',mode='lines')
    fig.update_layout(height=320,hovermode='x unified',margin=dict(l=5,r=5,t=15,b=10),yaxis_title='조원')
    st.plotly_chart(fig,use_container_width=True)
    fig2=go.Figure()
    for k in ('예탁금 오실레이터(%)','신용 오실레이터(%)'):
        fig2.add_scatter(x=view.index,y=view[k],name=k,mode='lines')
    fig2.add_hline(y=0,line_width=1)
    fig2.update_layout(height=270,hovermode='x unified',margin=dict(l=5,r=5,t=15,b=10),yaxis_title='5/20 오실레이터 (%)')
    st.plotly_chart(fig2,use_container_width=True)
    with st.expander('원자료·금융투자협회 공식 수치 CSV 다운로드'):
        data=df.sort_index(ascending=False)
        st.dataframe(data.round(4),use_container_width=True)
        st.download_button('📥 금융투자협회 증시자금 CSV',df.to_csv().encode('utf-8-sig'),
                           file_name='miner_kofia_liquidity.csv',mime='text/csv',key='miner_kofia_liquidity_csv')
    url='https://freesis.kofia.or.kr/stat/FreeSIS.do?parentDivId=MSIS10000000000000&serviceId=STATSCU01000000'
    st.caption(f'금융투자협회 FreeSIS · [증시자금추이]({url}60) · [신용공여 잔고 추이]({url}70) · 원자료 단위 백만원')
