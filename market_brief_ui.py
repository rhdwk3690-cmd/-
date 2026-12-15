"""Compact market rows. Separate sources, trading dates and contract units."""
from datetime import date, datetime
from html import escape
from math import isfinite
from zoneinfo import ZoneInfo
import streamlit as st
from kis_futures_flow import read_futures

NAMES = ('코스피', '코스닥', '코스피200 선물')
ACTORS = ('외국인', '기관', '개인')


def value(n, unit='억'):
    if n is None:
        return '대기'
    tone = 'up' if n > 0 else 'down' if n < 0 else ''
    text = f'{n:+,.0f}' if unit == '계약' else f'{n:+,.2f}'.rstrip('0').rstrip('.')
    if n == 0:
        text = '0'
    elif text in ('+0','-0'):
        text = ('+' if n > 0 else '−')+'0.01 미만'
    return f'<b class="{tone}">{text}{unit}</b>'


def select_row(name, day, manual, kis, today):
    # Dated observations only. Prefer KRX, then KIS for the same trading day.
    candidates = []
    def add(stamp, source, amounts, priority):
        try:
            d = date.fromisoformat(stamp)
            if d > today or d.weekday() >= 5 or not all(type(x) in (int,float) and isfinite(x) for x in amounts):
                return
            candidates.append((stamp,priority,source,amounts))
        except (ValueError,TypeError,OverflowError):
            return
    future = name == NAMES[2]
    if name in manual:
        rec = manual[name]
        items = [rec[k] for k in ('외국인','기관합계','개인')]
        add(day,'KRX', [v.get('contracts') if future else v['net']/1e8 for v in items],3)
    if future and kis and kis[0] and kis[0][0]:
        top=kis[0][0][0]
        qty=[top.get(a+'(계약)') for a in ACTORS]
        if all(type(x) is int for x in qty):
            add(top.get('기준일'),'한투 이전' if kis[1] else '한투',qty,2)
    if not future:
        if kis and kis[0] and kis[0][0]:
            top = kis[0][0][0]
            add(top.get('기준일'),'한투 이전' if kis[1] else '한투',[top.get(a) for a in ACTORS],2)
    if candidates:
        stamp,_,source,amounts = max(candidates)
        return stamp,source,amounts


def latest_futures():
    obj=st.session_state.get('krx_markets') or {}
    return select_row(NAMES[2],obj.get('date'),obj.get('markets',{}),
                      read_futures(),datetime.now(ZoneInfo('Asia/Seoul')).date())


def snapshot():
    from dashboard_quality import saved
    from krx_market_ui import current
    from kis_activity_ui import read
    today = datetime.now(ZoneInfo('Asia/Seoul')).date()
    day = saved('kr_flow').get('date')
    day = (st.session_state.get('krx_markets') or {}).get('date') or day
    manual = current(day)
    private = st.session_state.get('portal_snapshot')
    rows = {}
    for name in NAMES:
        kis = None
        if not private:
            try:
                kis = read_futures() if name==NAMES[2] else read('market',name)
            except (ValueError,TypeError,KeyError,OSError,RuntimeError):
                pass
        rows[name] = select_row(name,day,manual,kis,today)
    return rows


def row_html(name, row, reference):
    future = name == NAMES[2]
    if not row:
        state = '한투 수신 또는 KRX 파일 대기' if future else '수신 대기'
        return f'<div class="mb-row"><strong>{name}</strong><small>{state}</small></div>'
    stamp,source,amounts = row
    label = stamp[5:].replace('-','/')+' · '+source
    if stamp < reference:
        label += ' · 이전'
    amount = value(amounts[0],'계약' if future else '억')
    return (f'<div class="mb-row"><strong>{name}</strong>'
            f'<small>{escape(label)}</small>{amount}</div>')


@st.fragment(run_every=180)
def foreign_summary():
    from dashboard_quality import saved
    rows = snapshot()
    reference = max([saved('kr_flow').get('date') or '',max(saved('krx_indices'),default='')]+[r[0] for r in rows.values() if r])
    body = ''.join(row_html(name,rows[name],reference) for name in NAMES)
    st.html('<section class="mb-panel"><strong>외국인 순매수</strong>'+body+'</section>')
    if any(rows.values()):
        with st.expander('기관·개인 순매수'):
            for market,row in rows.items():
                if not row:
                    continue
                stamp,source,(_,institution,individual) = row
                unit = '계약' if market == NAMES[2] else '억'
                st.html(f'<div class="mb-detail"><strong>{market}</strong>　<small>{stamp} · {source}</small>'
                        f'<div>기관 {value(institution,unit)}　개인 {value(individual,unit)}</div></div>')


def liquidity(stamp,deposit,credit):
    values = [('예탁금',f'{deposit:.2f}조'), ('신용융자',f'{credit:.2f}조'),
              ('신용/예탁',f'{100*credit/deposit:.2f}%')]
    items = ''.join(f'<div><small>{k}</small><strong>{v}</strong></div>' for k,v in values)
    st.html(f'<section class="mb-panel"><strong>증시 자금</strong>　<small>{escape(stamp)}</small>'
            f'<div class="mb-funds">{items}</div></section>')
