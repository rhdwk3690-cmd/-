"""Individual stock study: verified source dates, trend and RS; not trade advice."""
from __future__ import annotations
import json
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf

ROOT = Path(__file__).resolve().parent

@st.cache_data(ttl=900, show_spinner=False)
def history(symbol: str):
    df = yf.download(symbol, period='1y', interval='1d', auto_adjust=True,
                     progress=False, threads=False)
    if df is None or df.empty:
        raise ValueError(f'{symbol}: 가격 이력이 없습니다')
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    needed = {'High','Low','Close'}
    if not needed.issubset(df.columns):
        raise ValueError(f'{symbol}: OHLC 누락')
    df = df[['High','Low','Close']].apply(pd.to_numeric, errors='coerce').dropna()
    df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
    df = df.loc[~df.index.duplicated(keep='last')].sort_index()
    if len(df)<90:
        raise ValueError(f'{symbol}: DI·ADX·RS 분석 이력 부족 ({len(df)}거래일)')
    return df


def dmi_snapshot(prices, period=14):
    high, low, close = prices['High'], prices['Low'], prices['Close']
    rise, fall = high.diff(), -low.diff()
    positive = rise.where((rise>fall)&(rise>0),0.0)
    negative = fall.where((fall>rise)&(fall>0),0.0)
    tr = pd.concat([high-low,(high-close.shift()).abs(),
                    (low-close.shift()).abs()],axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/period,adjust=False,min_periods=period).mean()
    plus = 100*positive.ewm(alpha=1/period,adjust=False,min_periods=period).mean()/atr.replace(0,np.nan)
    minus = 100*negative.ewm(alpha=1/period,adjust=False,min_periods=period).mean()/atr.replace(0,np.nan)
    dx = 100*(plus-minus).abs()/(plus+minus).replace(0,np.nan)
    adx = dx.ewm(alpha=1/period,adjust=False,min_periods=period).mean()
    last = {'plus_di':plus.iloc[-1],'minus_di':minus.iloc[-1],
            'adx':adx.iloc[-1],'atr_pct':atr.iloc[-1]/close.iloc[-1]*100}
    if any(pd.isna(v) for v in last.values()):
        raise ValueError('DMI/ATR 계산에 필요한 유효 데이터가 부족합니다')
    return {key:float(value) for key,value in last.items()}


def render():
    st.caption('거래대금 TOP200에서 종목을 골라 수급·추세·상대강도와 공시 실적을 확인합니다.')
    from dashboard_quality import saved
    rank = saved('kr_flow')
    if rank.get('status') != 'verified' or not isinstance(rank.get('top200'),list):
        st.warning('종목 목록의 확정 데이터가 없습니다.')
        return
    stocks = rank['top200']
    options = {f"{x['name']} · {x['ticker']} ({x['market']})":x for x in stocks
               if x.get('ticker') and x.get('market') in ('KOSPI','KOSDAQ')}
    if not options:
        st.warning('종목 목록이 비었습니다.');return
    target=st.session_state.pop('study_request',None)
    if target:
        match=next((label for label,item in options.items() if item['ticker']==target),None)
        if match:
            st.session_state['miner_study_stock']=match
        else:
            st.warning('선택한 종목이 현재 TOP200에 없습니다. 목록에서 다시 선택하세요.')
    history_codes=st.session_state.get('desk_recent_stocks',[])
    labels={v['ticker']:k for k,v in options.items()}
    if 'miner_study_stock' not in st.session_state and history_codes and history_codes[0] in labels:
        st.session_state['miner_study_stock']=labels[history_codes[0]]
    name=st.selectbox('거래대금 TOP200 종목 검색',list(options),key='miner_study_stock')
    row=options[name]
    prior=[k for k in history_codes if k in labels and k!=row['ticker']][:4]
    st.session_state['desk_recent_stocks']=[row['ticker']]+prior
    def reopen(label):
        st.session_state['miner_study_stock']=label
    if prior:
        with st.container(horizontal=True,key='desk_recent',vertical_alignment='center',gap='small'):
            st.caption('최근 본 종목')
            for key in prior:
                st.button(options[labels[key]]['name'],key='revisit_'+key,on_click=reopen,args=(labels[key],))

    code, market = row['ticker'], row['market']
    benchmark = '^KS11' if market=='KOSPI' else '^KQ11'
    symbol = code+('.KS' if market=='KOSPI' else '.KQ')
    asof = rank['date']
    origin='KRX' if rank.get('date_quality')=='official_requested_date' else '대체 시세'
    if st.session_state.get('portal_snapshot'):origin='금융위 공공데이터포털'
    st.caption(f"{origin} 기준일 {asof} · 거래대금 순위 {stocks.index(row)+1}위 · 당일 자료 아닐 수 있음")
    cols = st.columns(3)
    cols[0].metric(f'{origin} 거래대금',f"{row['traded_krw']/1e8:,.0f}억")
    cols[1].metric(f'{origin} 종가',f"{row['close']:,.0f}원")
    cols[2].metric('시장',market)
    from flow_pages import load_top, get_snapshot
    try:
        frame,meta=load_top()
        records,issue,flow=get_snapshot(frame,meta)
        record=records.get(code) or {}
        if not issue and meta['date']==asof and record.get('date')==asof:
            st.markdown('#### 종목별 순매수')
            st.caption(f"{flow['source']} · {asof} · NXT 제외")
            for c,key,label in zip(st.columns(3),['foreign_net_krw','institution_net_krw','individual_net_krw'],['외국인','기관','개인']):
                v=record.get(key)
                c.metric(label,f'{v/1e8:+,.1f}억' if type(v) is int else '자료 없음')
        else:
            st.info('이 종목의 동일 기준일 수급이 없습니다. TOP 200에서 KRX CSV를 적용하면 이 화면에 연동됩니다.')
    except (OSError,ValueError,TypeError,KeyError):
        st.caption('수급 파일 검증 보류')
    st.markdown('#### 추세 · 상대강도 (일봉)')
    try:
        stock = history(symbol)
        index = history(benchmark)
        cutoff=pd.Timestamp(asof)
        common_dates=stock.index.intersection(index.index)
        common_dates=common_dates[common_dates<=cutoff]
        if len(common_dates)<61:
            raise ValueError('기준일 이전 공통 거래일이 부족합니다.')
        end=common_dates[-1]
        stock=stock.loc[:end]
        index=index.loc[:end]
        if end!=cutoff:
            st.warning(f'가격·지수 공통 종가 {end:%Y-%m-%d} 기준 · TOP200 거래일과 다릅니다.')
        dmi = dmi_snapshot(stock)
        st.caption(f'가격일 {stock.index[-1]:%Y-%m-%d} · 지수일 {index.index[-1]:%Y-%m-%d} · 출처 Yahoo Finance (지연 가능)')
        cols=st.columns(4)
        cols[0].metric('+DI',f"{dmi['plus_di']:.1f}")
        cols[1].metric('-DI',f"{dmi['minus_di']:.1f}")
        cols[2].metric('ADX',f"{dmi['adx']:.1f}")
        cols[3].metric('ATR / 주가',f"{dmi['atr_pct']:.2f}%")
        common = stock['Close'].to_frame('stock').join(index['Close'].to_frame('index'),how='inner').dropna()
        if len(common)>=61 and common.index[-61:].equals(index.index[-61:]):
            dstock = common['stock'].iloc[-1]/common['stock'].iloc[-61]-1
            dindex = common['index'].iloc[-1]/common['index'].iloc[-61]-1
            st.metric('60거래일 상대수익률(RS)',f'{(dstock-dindex)*100:+.2f}%p')
            st.caption('RS = 종목 60거래일 수익률 − 비교지수 60거래일 수익률. DI/ADX와 결합해도 매수 신호로 검증된 것은 아닙니다.')
        else:
            st.info('RS 비교를 위한 공통 거래일이 부족합니다.')
        st.line_chart(stock['Close'].tail(120),height=250)
    except (ValueError, KeyError, TypeError) as exc:
        st.warning(f'추세 데이터가 아직 준비되지 않았습니다: {exc}')
    except Exception as exc:
        st.warning(f'외부 가격 데이터 수집 오류: {type(exc).__name__}')
    # MINER_DART_YOY_QOQ_STOCK_V1
    from quarter_fundamentals_ui import render_stock_quarter
    render_stock_quarter(code)

    # MINER_TREND_COMPARISON_RS_DMI_ATR_V1
    from trend_candidates_ui import render_candidates
    render_candidates()
