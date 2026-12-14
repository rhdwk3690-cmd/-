"""Market participation and ETF primary / secondary activity."""
from pathlib import Path
import json
from datetime import datetime, date
from zoneinfo import ZoneInfo

import streamlit as st
import pandas as pd
import plotly.graph_objects as go

DATA = Path(__file__).resolve().parent/'data'


def read(kind):
    from dashboard_quality import saved
    return saved('pulse_'+kind)


def stale(day):
    from dashboard_quality import saved
    anchor = saved('kr_flow')['date']
    lag = (datetime.now(ZoneInfo('Asia/Seoul')).date()-date.fromisoformat(day)).days
    return day != anchor or not 0 <= lag <= 4


def download(df, key, label='CSV 다운로드'):
    st.download_button(label, df.to_csv(index=False).encode('utf-8-sig'),
                       f'{key}.csv', 'text/csv', key=key)


def series(h, market):
    frame = pd.DataFrame([h[k][market] for k in sorted(h)], index=sorted(h),
                         columns=['상승','하락','보합','상위10','전체'])
    frame['ADR20'] = 100*frame['상승'].rolling(20).sum()/frame['하락'].rolling(20).sum().replace(0,float('nan'))
    frame['상위10 비중(%)'] = 100*frame['상위10']/frame['전체']
    frame['상승 비중(%)'] = 100*frame['상승']/frame[['상승','하락','보합']].sum(axis=1)
    return frame


def alert(df, price):
    if len(df)<25 or df.ADR20.tail(6).isna().any() or price is None:
        return None
    last = df.iloc[-1]
    days = pd.to_datetime(df.index[-25:])
    end = days[-1]
    if 'Close' not in price or not price.index.is_unique or not price.index.is_monotonic_increasing:
        return None
    if not price.index[price.index<=end][-25:].equals(days):
        return None
    closes = price['Close'].reindex(days)
    if closes.isin([float('inf'),-float('inf')]).any() or closes.isna().any() or (closes <= 0).any():
        return None
    change = 100*(closes.iloc[-1]/closes.iloc[-6]-1)
    delta = last.ADR20 - df.ADR20.iloc[-6]
    concentration = last['상위10 비중(%)']-df['상위10 비중(%)'].iloc[-6]
    label = ('쏠림 경고' if concentration>0 else '시장 폭 약화') if change>0 and delta<0 else '괴리 조건 미충족'
    return label,change,delta,concentration


def show_risk(datasets):
    st.subheader('시장 쏠림 점검')
    h=read('breadth')
    if not h:
        st.info('KRX 시장 폭 데이터 수집 대기 중')
        return
    day=max(h)
    delayed=stale(day)
    st.caption(f'{day} · KRX 거래대금이 있는 주식 기준 · 최근 5거래일 변화')
    for market,col in zip(('KOSPI','KOSDAQ'),st.columns(2)):
        df=series(h,market)
        with col:
            row=df.iloc[-1]
            result=None if delayed else alert(df,datasets.get(market))
            adr='산출 대기' if pd.isna(row.ADR20) else f'{row.ADR20:.1f}'
            with st.container(border=True):
                if result:
                    label,ret,delta,share=result
                    if label=='쏠림 경고':
                        st.warning(f'{market} · {label}')
                    else:
                        st.markdown(f'**{market}**　{label}')
                    st.write(f'ADR20 **{adr}**　상위 10종목 비중 **{row["상위10 비중(%)"]:.1f}%**')
                    st.caption(f'5일 변화　지수 {ret:+.2f}% · ADR20 {delta:+.1f}p · 비중 {share:+.1f}%p')
                else:
                    st.markdown(f'**{market}**　판정 보류')
                    st.caption(f'ADR20 {adr} · 상위 10종목 비중 {row["상위10 비중(%)"]:.1f}%')
                    st.caption('자료 지연 또는 지수와 일치하는 25거래일 부족')
            with st.expander(market+' 추이와 근거'):
                st.line_chart(df[['ADR20']].dropna())
                st.line_chart(df[['상위10 비중(%)','상승 비중(%)']])
                download(df.rename_axis('기준일').reset_index(),market+'_breadth')
    st.caption('지수가 오르고 ADR20이 하락하면 시장 폭 약화, 상위 10종목 거래대금 비중도 오르면 쏠림 경고입니다. ADR20은 20일 상승 종목 수 합계 ÷ 하락 종목 수 합계 × 100입니다. 지수는 KRX 종가를 사용합니다.')

def daily(h):
    days=sorted(h)
    rows=[]
    for prev,day in zip(days,days[1:]):
        for code,(name,units,nav,traded) in h[day].items():
            before=h[prev].get(code)
            flow=None
            if before and before[1]>0 and units>0 and before[2] and nav and nav>0:
                if 0.55 < nav/before[2] < 1.8:
                    flow=(units-before[1])*nav/1e8
            rows.append([day,prev,code,name,flow,traded/1e8,units,nav])
    return pd.DataFrame(rows,columns=['기준일','비교일','코드','ETF','순설정 추정(억)','거래대금(억)','상장좌수','NAV(원)'])


def show_etf():
    st.caption('상장좌수로 추정한 순설정과 장내 거래대금을 비교합니다.')
    h=read('etf')
    if len(h)<2:
        st.info('KRX ETF 자료가 2거래일 이상 필요합니다.')
        return
    day=max(h)
    if stale(day):
        st.warning('TOP200 기준일과 다르거나 자료가 지연됐습니다. 아래 수치는 과거 자료입니다.')
    from dashboard_quality import saved
    calendar=sorted(d for d in saved('krx_indices') if d<=day)
    if not calendar or day not in calendar or calendar.index(day)==0 or sorted(h)[-2]!=calendar[calendar.index(day)-1]:
        st.warning('KRX 지수와 ETF의 최근 두 거래일이 일치하지 않아 순설정 추정을 보류합니다.')
        return
    all_rows=daily(h)
    f,t='순설정 추정(억)','거래대금(억)'
    def reset_etfs():
        st.session_state.update(etf_term='',etf_exclude=False,etf_order='순설정')
    with st.container(horizontal=True,vertical_alignment='bottom',key='etf_lookup'):
        q=st.text_input('ETF 이름 또는 코드 검색',placeholder='반도체, 069500',key='etf_term').strip()
        st.button('초기화',icon=':material/restart_alt:',key='etf_reset',on_click=reset_etfs)
    exclude=st.checkbox('레버리지·인버스 제외',key='etf_exclude',help='이름에 레버리지 또는 인버스가 들어간 ETF를 제외합니다.')
    latest=all_rows[all_rows['기준일']==day].copy()
    if exclude:
        latest=latest[~latest['ETF'].str.contains('레버리지|인버스|leverage|inverse',case=False)]
    if q:
        latest=latest[latest['ETF'].str.contains(q,case=False,regex=False)|latest['코드'].str.contains(q,case=False,regex=False)]
    if latest.empty:
        st.info('기준일에 일치하는 ETF가 없습니다.')
        return
    sub=all_rows[all_rows['코드'].isin(latest['코드'])] if q or exclude else all_rows
    now=latest.copy()
    st.subheader(f'검색 결과 {len(now):,}개' if q or exclude else '전체 ETF')
    if q or exclude:
        st.caption('요약·차트·다운로드 모두 현재 선택한 코드 기준입니다.')
    st.caption(f'KRX · {day} · 직전 자료일 {latest.iloc[0]["비교일"]} · 좌수 비교 가능 {latest[f].count():,}/{len(latest):,}개')
    a,b,c=st.columns(3)
    total=latest[f].sum(min_count=1)
    a.metric('순설정 추정',f'{total:+,.0f}억' if pd.notna(total) else '산출 대기')
    b.metric('장내 거래대금',f'{latest[t].sum():,.0f}억')
    c.metric('순설정 / 순환매 ETF',f'{(latest[f]>0).sum()} / {(latest[f]<0).sum()}')
    with st.expander('순설정과 장내 거래대금 읽는 법'):
        st.caption('1차 시장은 상장좌수 증감 × 당일 NAV로 추정합니다. 신규 상장·NAV 누락·급변은 제외하며 분할이나 상장 반영 시차로 실제 설정액과 다를 수 있습니다. 2차 시장 거래대금에는 매도와 매수가 함께 있어 방향을 알 수 없습니다.')
    g=sub.groupby('기준일')[[f,t]].sum(min_count=1)
    fig=go.Figure()
    fig.add_bar(x=g.index,y=g[f],name=f,marker_color=['#d97706' if v>=0 else '#3288cc' for v in g[f]])
    fig.add_scatter(x=g.index,y=g[t],name=t,yaxis='y2',line_color='#63e0ca',mode='lines+markers')
    fig.update_layout(yaxis_title='순설정 추정(억)',yaxis2=dict(overlaying='y',side='right',title='거래대금(억)',rangemode='tozero'),legend=dict(orientation='h',y=1.19),height=355,margin=dict(t=72,b=40,l=20,r=20),hovermode='x unified',xaxis_type='category')
    st.plotly_chart(fig,use_container_width=True)
    dates=sorted(h)[1:]
    g=g.reindex(dates)
    for n in (5,20):
        sums=sub[sub['기준일'].isin(dates[-n:])].groupby('코드')[f].sum(min_count=n)
        now[f'{n}일 누적 순설정(억)']=now['코드'].map(sums)
    st.caption('개별 ETF의 5일·20일 누적은 기간 내 자료가 모두 있는 경우만 표시합니다. 미확인 값은 합계에서 제외됩니다.')
    from dashboard_quality import saved
    complete=calendar[-21:]==sorted(h)[-21:]
    if not complete:
        st.warning('지수와 ETF의 최근 거래일이 달라 누적 및 평균 비교를 보류합니다.')
        now[['5일 누적 순설정(억)','20일 누적 순설정(억)']]=float('nan')
    elif len(g)>=20:
        avg=g.tail(20).mean()
        short=g.tail(5).mean()
        if g.tail(20).isna().any().any() or not avg[t]>0:
            st.caption('일별 자료 부족 또는 거래대금 0으로 5일·20일 비교를 보류합니다.')
        else:
            x,y=st.columns(2)
            x.metric('순설정 일평균 차이 · 5일 − 20일',f'{short[f]-avg[f]:+,.1f}억')
            y.metric('거래대금 변화 · 5일 / 20일 − 1',f'{100*(short[t]/avg[t]-1):+.1f}%')
    else:
        st.caption(f'5일·20일 비교에 필요한 자료 {len(g)}/20일')
    order=st.radio('순위',['순설정','순환매','거래대금','5일 누적','20일 누적'],horizontal=True,key='etf_order')
    sort_col={'거래대금':t,'5일 누적':'5일 누적 순설정(억)','20일 누적':'20일 누적 순설정(억)'}.get(order,f)
    now=now.sort_values(sort_col,ascending=order=='순환매',na_position='last')
    leading=['ETF',sort_col]+[k for k in (f,t,'코드') if k!=sort_col]
    st.dataframe(now[leading+[k for k in now if k not in leading]].round(2),hide_index=True,width='stretch',
                 column_config={'ETF':st.column_config.TextColumn('ETF',width=138,pinned=True)})
    download(now,'etf_rank','기준일 순위 CSV')
    download(sub,'etf_history','기간 전체 CSV')
