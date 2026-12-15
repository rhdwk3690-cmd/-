"""One-page daily market report built from saved KRX snapshots."""
import streamlit as st
from dashboard_quality import saved
from dashboard_notes import note


def _pct(now, before):
    return 100 * (now / before - 1) if before else 0.0


def build_report():
    indices = saved('krx_indices')
    breadth = saved('pulse_breadth')
    if len(indices) < 2:
        return None, None
    days = sorted(indices)
    day, prev = days[-1], days[-2]
    lines = [f'# 광부 투자터미널 리포트 · {day}', '']
    rows = []
    for market in ('KOSPI', 'KOSDAQ'):
        close = indices[day][market][1]
        before = indices[prev][market][1]
        pct = _pct(close, before)
        b = breadth.get(day, {}).get(market)
        up_down = f'상승 {b[0]:,} / 하락 {b[1]:,}' if b else '등락 종목 수 미확인'
        turnover = f'거래대금 {b[4] / 1e8:,.0f}억' if b and len(b) > 4 else ''
        rows.append((market, close, pct, up_down, turnover))
        lines.append(f'- **{market}** {close:,.2f} ({pct:+.2f}%) · {up_down}'
                     + (f' · {turnover}' if turnover else ''))
    # 20-day ADR from breadth history when available.
    recent = [d for d in sorted(breadth) if d <= day][-20:]
    if len(recent) >= 5:
        lines.append('')
        for market in ('KOSPI', 'KOSDAQ'):
            up = sum(breadth[d][market][0] for d in recent if market in breadth[d])
            down = sum(breadth[d][market][1] for d in recent if market in breadth[d])
            if down:
                lines.append(f'- {market} ADR{len(recent)} {100 * up / down:.1f}%'
                             ' (100% 위면 오르는 종목이 더 많음)')
    lines += ['', '자료: KRX 마감 기준. 투자 권유가 아닌 정보 제공·연구용입니다.']
    return day, ('\n'.join(lines), rows)


def render():
    note('저장된 KRX 마감 자료로 만든 한 장 요약입니다.')
    day, report = build_report()
    if not report:
        st.info('리포트를 만들 지수 자료가 부족합니다.')
        return
    text, rows = report
    st.subheader(f'{day} 마감 리포트')
    cols = st.columns(len(rows))
    for col, (market, close, pct, up_down, turnover) in zip(cols, rows):
        col.metric(market, f'{close:,.2f}', f'{pct:+.2f}%')
        col.caption(up_down + (f' · {turnover}' if turnover else ''))
    st.markdown(text)
    st.download_button('리포트 내려받기 (.md)', text.encode('utf-8'),
                       f'gwangbu_report_{day}.md', 'text/markdown')
