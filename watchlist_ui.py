"""관심종목 신호등 + 진입 계산기.

저장 방식: Streamlit 세션 + URL 쿼리 파라미터(?watch=005930,000660).
서버에 계좌·개인 데이터를 저장하지 않으므로, 주소를 북마크하면
같은 관심종목을 다시 열 수 있다. 신호는 저장된 KRX 확정 자료
(kr_flow TOP200, kr_top_technicals)만 사용하고 기준일을 표시한다.
"""
from __future__ import annotations
import streamlit as st
from dashboard_quality import saved


def _codes_from_url():
    raw = st.query_params.get('watch', '')
    return [c.strip() for c in str(raw).split(',') if c.strip()]


def _signal(row):
    """추세·과열 신호등. 자료가 없으면 ⚪."""
    if not row or 'issue' in row:
        return '⚪ 자료 없음'
    plus, minus = row.get('plus'), row.get('minus')
    atr_pct, rs60 = row.get('atr_pct'), row.get('rs60')
    if plus is None or minus is None:
        return '⚪ 자료 없음'
    trend = '🟢 상승 추세' if plus > minus else '🔴 하락 추세'
    heat = ''
    if atr_pct is not None and atr_pct >= 6:
        heat = ' · 🟠 변동성 과열(ATR 6%↑)'
    rs = f' · RS60 {rs60:+.1f}%p' if rs60 is not None else ''
    return trend + heat + rs


def render_watchlist():
    rank = saved('kr_flow')
    tech = saved('kr_top_technicals')
    stocks = rank.get('top200') or []
    options = {f"{x['name']} · {x['ticker']}": x['ticker'] for x in stocks
               if x.get('ticker') and x.get('name')}
    if not options:
        st.info('종목 목록 확정 데이터가 없어 관심종목을 표시할 수 없습니다.')
        return
    by_code = {v: k for k, v in options.items()}
    if 'watch_codes' not in st.session_state:
        st.session_state['watch_codes'] = [c for c in _codes_from_url() if c in by_code]
    picked = st.multiselect(
        '관심종목 (거래대금 TOP200에서 선택)', list(options),
        default=[by_code[c] for c in st.session_state['watch_codes'] if c in by_code],
        key='watch_pick')
    codes = [options[p] for p in picked]
    st.session_state['watch_codes'] = codes
    if codes:
        st.query_params['watch'] = ','.join(codes)
    elif 'watch' in st.query_params:
        del st.query_params['watch']
    st.caption('저장: 이 브라우저 세션 + 주소창 URL(?watch=코드). 주소를 북마크하면 그대로 다시 열립니다. 서버에는 저장하지 않습니다.')
    if not codes:
        st.info('관심종목을 선택하면 추세·과열 신호등이 한 줄씩 표시됩니다.')
        return
    rows = tech.get('rows') or {}
    names = {x['ticker']: x for x in stocks}
    st.caption(f"기준일 {tech.get('date') or rank.get('date') or '확인 중'} · KRX 확정 · 수급은 종목 분석 수급 탭에서 확인")
    for code in codes:
        item = names.get(code, {})
        row = rows.get(code)
        close = item.get('close')
        price = f"{close:,.0f}원" if isinstance(close, (int, float)) else '가격 자료 없음'
        st.markdown(f"**{item.get('name', code)}** ({code}) · {price} · {_signal(row)}")


def entry_calculator(close, atr_pct):
    """ATR 기반 손절선·1R/2R 목표가·적정 비중. close/atr_pct 없으면 보류."""
    st.markdown('#### 진입 계산기 (ATR 기준)')
    if not close or not atr_pct:
        st.info('현재가 또는 ATR 자료가 없어 진입 계산을 보류합니다.')
        return
    a, b, c = st.columns(3)
    mult = a.slider('손절 ATR 배수', 1.0, 3.0, 2.0, 0.5, key='entry_atr_mult')
    risk_pct = b.slider('1회 손실 허용 (계좌 %)', 0.5, 3.0, 1.0, 0.5, key='entry_risk')
    equity = c.number_input('계좌 금액(만원) · 선택', min_value=0.0, step=100.0,
                            key='entry_equity')
    stop_pct = atr_pct * mult
    stop = close * (1 - stop_pct / 100)
    r_value = close - stop
    weight = min(100.0, risk_pct / stop_pct * 100) if stop_pct else 0
    cols = st.columns(4)
    cols[0].metric('손절선', f'{stop:,.0f}원', f'-{stop_pct:.1f}%')
    cols[1].metric('1R 목표가', f'{close + r_value:,.0f}원', f'+{stop_pct:.1f}%')
    cols[2].metric('2R 목표가', f'{close + 2 * r_value:,.0f}원', f'+{2 * stop_pct:.1f}%')
    cols[3].metric('적정 비중 상한', f'{weight:.1f}%')
    if equity:
        amount = equity * weight / 100
        shares = int(amount * 10000 // close) if close else 0
        st.caption(f'계좌 {equity:,.0f}만원 기준 최대 투입 약 {amount:,.0f}만원 · 약 {shares:,}주 '
                   f'(손절 시 손실 약 {equity * risk_pct / 100:,.1f}만원)')
    st.caption('ATR 손절·포지션 사이징 실험 규칙입니다. 갭 하락 시 손절선보다 큰 손실이 날 수 있습니다.')
