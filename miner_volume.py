"""Read validated KRX daily index observations without third-party volume substitution."""
from dashboard_quality import saved
import pandas as pd
import streamlit as st
import numpy as np

def install(yahoo_loader,original_state):
    @st.cache_data(ttl=300, show_spinner=False)
    def build_signal_data(ticker,hist,feed):
        name={'^KS11':'KOSPI','^KQ11':'KOSDAQ'}[ticker]
        days=sorted(hist)
        if len(days)<205:
            raise ValueError(f'KRX 지수 {len(days)}일 확보 · 205거래일 필요')
        frame=pd.DataFrame([hist[d][name] for d in days],index=pd.to_datetime(days),columns=['Close','Low','Volume'])
        if (not np.isfinite(frame.to_numpy(dtype=float)).all() or (frame<=0).any().any()
            or (frame.Low>frame.Close).any() or (frame.index.dayofweek>4).any()
            or (frame.index.to_series().diff().dt.days>12).any()):
            raise ValueError('KRX 지수 거래일·저가·종가·거래량 오류')
        age=(pd.Timestamp.now(tz='Asia/Seoul').date()-frame.index[-1].date()).days
        if not 0<=age<=4:
            raise ValueError('저장된 지수 기준일 지연 또는 미래 날짜')
        for n in (20,50,200):
            frame[f'MA{n}']=frame.Close.rolling(n).mean()
        frame.attrs.update(index_volume_source=feed+' · '+name,index_volume_matched=len(frame))
        return frame

    def load_signal_data(ticker):
        feed='금융위 공공데이터포털 · KRX 기존 이력 포함' if st.session_state.get('portal_snapshot') else 'KRX Open API'
        return build_signal_data(ticker,saved('krx_indices'),feed)
    load_signal_data.clear=build_signal_data.clear

    def signal_volume_ok(df):
        """판정에 필요한 최소 80일 연속 정상 거래량 검사."""
        if len(df) < 80:
            return False
        x = df[['Close', 'Low', 'Volume']].tail(80).apply(pd.to_numeric, errors='coerce')
        return bool(x.notna().all().all() and (x > 0).all().all())


    def oneil_market_state(df):
        """거래량이 끊긴 옛 구간은 제외, 최신일 결측이면 판정 보류."""
        empty = dict(status='판정 보류', day1=None, rally_days=0,
                     ftd=None, dd=[], events=[], reason='')
        if len(df) < 80:
            empty['reason'] = '지수 일봉 80거래일 미만'
            return empty
        valid = (df[['Close', 'Low', 'Volume']]
                 .apply(pd.to_numeric, errors='coerce'))
        valid = valid.notna().all(axis=1) & (valid > 0).all(axis=1)
        if not bool(valid.iloc[-1]):
            empty['reason'] = ('최신 거래일의 거래량 확인 불가 · '
                               + str(df.attrs.get('index_volume_source', '출처 미확인')))
            return empty
        good = 0
        for item in valid.iloc[::-1]:
            if not bool(item):
                break
            good += 1
        if good < 80:
            empty['reason'] = f'최근 연속 유효 거래량 {good}일 · 최소 80일 필요'
            return empty
        # 기존 50일선 및 시장 상태 계산식은 유지. 최대 260일만 사용.
        clean = df.tail(min(good, 260)).copy()
        state = original_state(clean)
        state['reason'] += f' · 검증된 거래량 {len(clean)}일'
        return state
    return load_signal_data, signal_volume_ok, oneil_market_state
