"""Individual stock study: verified source dates, trend and RS; not trade advice."""
from __future__ import annotations
import json
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import streamlit as st
from dashboard_notes import note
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
    with st.expander('⭐ 관심종목 신호등', expanded=True):
        try:
            from watchlist_ui import render_watchlist
            render_watchlist()
        except Exception as exc:
            st.caption(f'관심종목 표시 보류 · {type(exc).__name__}')
    name = st.selectbox('거래대금 TOP200 종목 검색', list(options), key='miner_study_stock')
    row = options[name]
    code, market = row['ticker'], row['market']
    benchmark = '^KS11' if market=='KOSPI' else '^KQ11'
    symbol = code+('.KS' if market=='KOSPI' else '.KQ')
    asof = rank['date']
    origin='KRX' if rank.get('date_quality')=='official_requested_date' else '대체 시세'
    if st.session_state.get('portal_snapshot'):origin='금융위 공공데이터포털'
    st.caption(f"{origin} 기준일 {asof} · 거래대금 순위 {stocks.index(row)+1}위 · 당일 자료 아닐 수 있음")
    cols = st.columns(3)
    cols[0].metric('현재가 (종가 기준)',f"{row['close']:,.0f}원")
    cols[1].metric(f'{origin} 거래대금',f"{row['traded_krw']/1e8:,.0f}억")
    cols[2].metric('시장',market)
    from inspect import signature
    lazy = 'on_change' in signature(st.tabs).parameters
    options = dict(on_change='rerun',key='study_tabs') if lazy else {}
    trend, statements, flows, compare, reports_tab=st.tabs(['추세·RS','실적','수급','종목 비교','증권사 리포트'],**options)
    show_reports = reports_tab.open if lazy else reports_tab.toggle('증권사 리포트 불러오기',key='study_reports')
    if show_reports:
        with reports_tab:
            _stock_reports(row,code)
    # Continue rendering the local data independently of the external report list.
    from flow_pages import load_top, get_snapshot
    with flows:
        from kis_activity_ui import flows as kis_stock_flows
        kis_stock_flows(code)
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
                st.info('KRX CSV 대조 자료가 없습니다. TOP 200에서 불러올 수 있습니다.')
        except (OSError,ValueError,TypeError,KeyError):
            st.caption('수급 파일 검증 보류')
    with trend:
        st.markdown('#### 추세 · 상대강도 (일봉)')
    # Render the local disclosures and comparisons before waiting for external quotes.
    from quarter_fundamentals_ui import render_stock_quarter
    from trend_candidates_ui import render_candidates
    with statements:
        render_stock_quarter(code)
    with compare:
        render_candidates()
    with trend, st.spinner('종목과 비교지수의 일봉을 조회하고 있습니다…'):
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
                note('RS = 종목 60거래일 수익률 − 비교지수 60거래일 수익률. DI/ADX와 결합해도 매수 신호로 검증된 것은 아닙니다.')
            else:
                st.info('RS 비교를 위한 공통 거래일이 부족합니다.')
            try:
                from watchlist_ui import entry_calculator
                entry_calculator(float(stock['Close'].iloc[-1]), dmi['atr_pct'])
            except Exception as exc:
                st.caption(f'진입 계산기 표시 보류 · {type(exc).__name__}')
            st.line_chart(stock['Close'].tail(120),height=250)
        except (ValueError, KeyError, TypeError) as exc:
            st.warning(f'추세 데이터가 아직 준비되지 않았습니다: {exc}')
        except Exception as exc:
            st.warning(f'외부 가격 데이터 수집 오류: {type(exc).__name__}')


def _stock_reports(row,code):
    try:
        import importlib
        import report_ui
        importlib.reload(report_ui)
        matched=[r for r in report_ui._broker_reports()
                 if row['name'] in r['제목'] or code in r['제목']]
        if matched:
            selected=st.session_state.get('report_selected')
            if selected and selected in matched:
                report_ui._show_pdf(selected)
            for r in matched[:20]:
                if st.button(r['제목'], key='stock_report_'+r['PDF'].rsplit('=',1)[-1], width='stretch'):
                    st.session_state['report_selected']=r
                    st.rerun()
                st.caption(f"{r['날짜']} · {r['증권사']} · {r['작성자']}")
        else:
            st.info('최근 14일 조회 목록에 이 종목 리포트가 없습니다.')
        st.caption('출처 한경 컨센서스 · 제목을 누르면 원문 PDF가 열립니다.')
    except Exception:
        st.warning('리포트 목록을 불러오지 못했습니다.')
