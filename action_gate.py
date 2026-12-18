"""행동 게이트: 기존 검증 신호를 한 줄 행동 판정으로 번역한다.

새 지표를 만들지 않는다. 시장환경 일지(검증된 판정 기록)의 최신 기록과
급락 위험 평가(scripts.market_watch)를 재사용하며, 데이터가 없으면
판정 보류로 표시한다. 권장 현금 구간은 실험 규칙이며 백테스트로
검증된 값이 아니다.
"""
from __future__ import annotations
from datetime import datetime
from zoneinfo import ZoneInfo
import streamlit as st

VERDICTS = {
    'expansion': ('매수 가능', '🟢', '#1f7a3d'),
    'conditional': ('선별 매수', '🟢', '#2e7d5b'),
    'watch': ('관망', '🟠', '#9a6a12'),
    'defensive': ('방어', '🔴', '#a32727'),
    'withheld': ('판정 보류', '⚪', '#555f6b'),
}
# 실험 규칙: 판정별 권장 현금 비중 구간(%). 검증 전 가드레일이다.
CASH_RANGES = {
    'expansion': (0, 10),
    'conditional': (10, 25),
    'watch': (25, 50),
    'defensive': (50, 80),
}


def latest_journal_record():
    from dashboard_quality import saved
    journal = saved('kr_market_regime_journal')
    records = journal.get('records') if isinstance(journal, dict) else None
    if not records:
        return None
    return records[-1]


def crash_levels(record):
    """급락 위험 수준을 시장별로 평가한다. 실패하면 빈 dict."""
    try:
        from dashboard_quality import saved
        from scripts.market_watch import evaluate
        anchor = saved('kr_flow').get('date')
        today = datetime.now(ZoneInfo('Asia/Seoul')).date()
        levels = {}
        for market in ('KOSPI', 'KOSDAQ'):
            audit = (record.get('qa') or {}).get(market, {}) if record else {}
            try:
                result = evaluate(market, saved('krx_indices'),
                                  saved('pulse_breadth'), audit, anchor, today)
                levels[market] = result['level']
            except Exception:
                levels[market] = None
        return levels
    except Exception:
        return {}


def gate_state():
    """최신 판정 + 급락 위험을 합친 행동 게이트 상태."""
    record = latest_journal_record()
    if not record or record.get('code') not in VERDICTS:
        return {'code': 'withheld', 'record': None, 'levels': {},
                'reasons': ['검증된 시장환경 판정 기록이 없습니다']}
    code = record['code']
    levels = crash_levels(record)
    reasons = list(record.get('reasons') or [])
    if any(level in ('급락 발생', '경계') for level in levels.values()):
        if code != 'defensive':
            reasons = ['급락 위험 경계 이상 — 행동 판정을 방어로 내립니다'] + reasons
        code = 'defensive'
    return {'code': code, 'record': record, 'levels': levels, 'reasons': reasons}


def evidence_numbers(record, levels):
    """근거 숫자 3개: 추세 조건, ADR20, 최대 유효 DD (+급락 수준)."""
    if not record:
        return []
    dd = record.get('dd_counts') or {}
    items = []
    if record.get('price_flags') is not None:
        items.append(('추세 조건', f"{record['price_flags']}/8"))
    if record.get('adr20_value') is not None:
        items.append(('ADR20', f"{record['adr20_value']:.1f}%"))
    if dd:
        items.append(('최대 유효 DD', f"{max(dd.values())}회"))
    shown = [f"{m} {lv}" for m, lv in levels.items() if lv]
    if shown:
        items.append(('급락 위험', ' · '.join(shown)))
    return items[:4]


def render_action_gate():
    state = gate_state()
    label, dot, color = VERDICTS[state['code']]
    record = state['record']
    day = record.get('date') if record else None
    evidence = evidence_numbers(record, state['levels'])
    cash = CASH_RANGES.get(state['code'])
    cash_text = f'권장 현금 {cash[0]}~{cash[1]}%' if cash else '권장 현금 산출 보류'
    ev_html = ''.join(
        f'<span style="margin-right:14px">{k} <b>{v}</b></span>' for k, v in evidence)
    st.html(
        f'<section style="border:2px solid {color};border-radius:14px;'
        f'padding:14px 18px;margin:6px 0 12px;background:rgba(16,26,40,.85)">'
        f'<div style="font-size:13px;opacity:.8">오늘의 행동 게이트'
        f'{" · KRX 확정 " + day if day else ""}</div>'
        f'<div style="font-size:34px;font-weight:800;line-height:1.25">{dot} {label}'
        f'<span style="font-size:17px;font-weight:600;margin-left:12px">{cash_text}</span></div>'
        f'<div style="font-size:15px">{ev_html}</div>'
        f'</section>')
    if state['reasons']:
        st.caption('근거: ' + ' · '.join(state['reasons'][:2])
                   + ' · 권장 현금 구간은 실험 규칙으로 백테스트 검증 전입니다.')
    return state


def render_risk_banner(context='종목 발굴'):
    """위험 국면이면 종목 화면 상단에 경고 배너를 띄운다."""
    state = gate_state()
    label, dot, _ = VERDICTS[state['code']]
    if state['code'] in ('defensive', 'watch'):
        record = state['record'] or {}
        st.warning(
            f"{dot} 시장 행동 게이트 **{label}**"
            f"{' (' + record['date'] + ' KRX 확정)' if record.get('date') else ''} — "
            f"{context} 결과가 좋아 보여도 신규 진입은 자제하고, "
            f"현금 비중과 손절 기준을 먼저 확인하세요.")
    return state


def render_cash_default():
    """계좌방어 첫 화면: 입력 없이 시장 위험도 기준 권장 현금 구간."""
    state = gate_state()
    label, dot, color = VERDICTS[state['code']]
    record = state['record'] or {}
    cash = CASH_RANGES.get(state['code'])
    evidence = evidence_numbers(record, state['levels'])
    ev_text = ' · '.join(f'{k} {v}' for k, v in evidence)
    with st.container(border=True):
        st.subheader('현재 시장 기준 권장 현금 비중')
        if cash:
            a, b = st.columns(2)
            a.metric('행동 게이트', f'{dot} {label}')
            b.metric('권장 현금 비중 구간', f'{cash[0]}~{cash[1]}%')
        else:
            st.info('검증된 시장 판정이 없어 권장 현금 비중을 산출하지 않습니다.')
        st.caption(
            f"{'KRX 확정 ' + record['date'] + ' · ' if record.get('date') else ''}"
            f"{ev_text + ' · ' if ev_text else ''}"
            '구간은 실험 규칙(백테스트 검증 전)이며, 아래 입력 계산기로 내 비중에 맞춰 조정하세요.')
    return state
