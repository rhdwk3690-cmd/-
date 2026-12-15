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


@st.cache_data(ttl=1800, show_spinner=False)
def _broker_reports():
    """Recent brokerage research list from Hankyung Consensus (기업/산업/시장)."""
    import re
    import requests
    from datetime import date, timedelta
    out = []
    seen = set()
    end = date.today()
    start = end - timedelta(days=14)
    jobs = [('CO', page) for page in range(1, 26)] + [(kind, page) for kind in ('IN', 'MA') for page in range(1, 11)]
    for kind, page in jobs:
        resp = requests.get('https://consensus.hankyung.com/analysis/list',
                            params={'now_page': page, 'report_type': kind,
                                    'sdate': start.isoformat(), 'edate': end.isoformat(),
                                    'pagenum': 20}, timeout=10,
                            headers={'User-Agent': 'Mozilla/5.0'})
        resp.raise_for_status()
        for row in re.findall(r'<tr[^>]*>(.*?)</tr>', resp.text, re.S):
            cells = [re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', c)).strip()
                     for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row, re.S)]
            link = re.search(r'/analysis/downpdf\?report_idx=(\d+)', row)
            if len(cells) >= 4 and link and cells[0][:2] == '20':
                # Filtered lists omit the 분류 column.
                if cells[1] in ('기업', '산업', '시장', '경제'):
                    label, title, author, broker = cells[1], cells[2], cells[3], cells[4]
                else:
                    label = {'CO': '기업', 'IN': '산업', 'MA': '시장'}[kind]
                    title, author, broker = cells[1], cells[2], cells[3]
                # Title cell repeats the headline; keep the first copy.
                half = len(title) // 2
                if title[:20] and title.find(title[:20], 10) > 0:
                    title = title[:title.find(title[:20], 10)].strip()
                if link.group(1) in seen:
                    continue
                seen.add(link.group(1))
                out.append({'날짜': cells[0], '분류': label, '제목': title,
                            '작성자': author, '증권사': broker,
                            'PDF': 'https://consensus.hankyung.com/analysis/downpdf?report_idx=' + link.group(1)})
    out.sort(key=lambda r: r['날짜'], reverse=True)
    return out


def _render_broker_reports():
    st.subheader('증권사 리포트')
    st.caption('출처 한경 컨센서스 · 제목을 누르면 원문 PDF가 열립니다.')
    try:
        with st.spinner('리포트 불러오는 중…'):
            reports = _broker_reports()
    except Exception:
        st.warning('리포트 목록을 불러오지 못했습니다. 잠시 뒤 새로고침하세요.')
        return
    if not reports:
        st.info('표시할 리포트가 없습니다.')
        return
    kinds = st.radio('분류', ['전체', '종목', '산업', '시장'], horizontal=True, key='report_kind')
    want = {'종목': '기업'}.get(kinds, kinds)
    query = st.text_input('종목·업종·증권사 검색', key='report_query').strip()
    shown = [r for r in reports
             if (kinds == '전체' or r['분류'] == want)
             and (not query or query in r['제목'] or query in r['증권사'])]
    st.caption(f'{len(shown)}건')
    selected = st.session_state.get('report_selected')
    if selected:
        _show_pdf(selected)
    for r in shown[:150]:
        if st.button(r['제목'], key='report_' + r['PDF'].rsplit('=', 1)[-1], width='stretch'):
            st.session_state['report_selected'] = r
            st.rerun()
        st.caption(f"{r['날짜']} · {r['분류']} · {r['증권사']} · {r['작성자']}")


@st.cache_data(ttl=3600, show_spinner=False)
def _pdf_bytes(url):
    import requests
    resp = requests.get(url, timeout=20, headers={
        'User-Agent': 'Mozilla/5.0',
        'Referer': 'https://consensus.hankyung.com/analysis/list'})
    resp.raise_for_status()
    return resp.content


def _show_pdf(report):
    st.markdown(f"**{report['제목']}**")
    st.caption(f"{report['날짜']} · {report['증권사']} · {report['작성자']}")
    try:
        data = _pdf_bytes(report['PDF'])
    except Exception:
        st.warning('PDF를 불러오지 못했습니다.')
        return
    st.download_button('PDF 내려받기', data, 'report.pdf', 'application/pdf')
    try:
        import fitz
        doc = fitz.open(stream=data, filetype='pdf')
        for page in doc:
            pix = page.get_pixmap(dpi=150)
            st.image(pix.tobytes('png'), width='stretch')
    except Exception:
        st.warning('본문 미리보기를 만들지 못했습니다. PDF 내려받기를 이용하세요.')
    if st.button('닫기', key='report_close'):
        st.session_state.pop('report_selected', None)
        st.rerun()


def render():
    _render_broker_reports()
