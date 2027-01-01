"""광부 투자터미널: 시장 전체 현물 수급과 거래대금 TOP200 표본을 구분.

전체 현물은 독립된 KRX 일별 검증 파일에서, TOP200은 별도 표본 수급에서 표시한다.
"""
from __future__ import annotations

import hashlib
from scripts.freshness import recent_weekend
import json
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dashboard_notes import note

from flow_signals import merge_history, rolling_strength, summarize_snapshot, valid_history

ROOT = Path(__file__).resolve().parent
from dashboard_quality import saved as _saved
MONEY_FIELDS = ('외국인 순매수(억)', '기관 순매수(억)', '개인 순매수(억)')
MARKET_NAMES = {'ALL': 'TOP 200 전체', 'KOSPI': '코스피 표본', 'KOSDAQ': '코스닥 표본'}


def load_top():
    obj = _saved('kr_flow')
    if obj.get('status') != 'verified' or not obj.get('date'):
        raise ValueError('TOP200 거래대금 원자료의 거래일이 검증되지 않았습니다.')
    df = pd.DataFrame(obj.get('top200') or [])
    required = {'ticker', 'name', 'market', 'traded_krw', 'close'}
    if len(df) != 200 or not required.issubset(df.columns):
        raise ValueError('TOP200 종목 수 또는 필수 컬럼이 올바르지 않습니다.')
    df['ticker'] = df['ticker'].astype(str).str.zfill(6)
    if df['ticker'].duplicated().any():
        raise ValueError('TOP200 종목코드가 중복됐습니다.')
    df['traded_krw'] = pd.to_numeric(df['traded_krw'], errors='coerce')
    if df['traded_krw'].isna().any() or (df['traded_krw'] <= 0).any():
        raise ValueError('TOP200 거래대금 값이 올바르지 않습니다.')
    df = df.sort_values('traded_krw', ascending=False, kind='stable').reset_index(drop=True)
    df.insert(0, '순위', range(1, len(df) + 1))
    return df, obj


def csv_panel():
    import csv
    from krx_csv_flow import build
    try:
        _, ranking = load_top()
    except (ValueError, KeyError, OSError):
        return
    day = ranking['date']
    key = 'krx_import'
    active = st.session_state.get(key)
    if active and active['date'] != day:
        st.session_state.pop(key, None)
        active = None
    with st.expander('종목별 순매수 CSV 개별 연결 · ' + day, expanded=False):
        st.markdown('[KRX 투자자별 순매수상위종목 열기](https://data.krx.co.kr/contents/MDC/MDI/outerLoader/index.cmd?screenId=MDCSTAT024)')
        st.caption(f'{day} 하루 · 전체시장 · KRX 거래만 · 금액 단위 원. 외국인과 기관합계를 각각 CSV로 저장하세요. 개인은 선택입니다.')
        st.caption('파일은 현재 세션에서만 사용합니다. 기준일 열이 없으면 직접 확인한 날짜를 사용합니다. 누락된 종목은 미확인으로 남깁니다.')
        if active and st.button('불러온 수급 지우기'):
            del st.session_state[key]
            st.rerun()
        with st.form('krx_files_' + day, clear_on_submit=True):
            files = [st.file_uploader(label, type=['csv']) for label in ('외국인', '기관합계', '개인 (선택)')]
            ok = st.checkbox(f'{day} 하루의 KRX 자료이며 주체와 원 단위를 확인했습니다.')
            if st.form_submit_button('수급 적용'):
                if not ok or not all(files[:2]):
                    st.warning('필수 CSV 2개와 확인란을 체크해 주세요.')
                else:
                    try:
                        st.session_state[key] = build(ranking, [f.getvalue() for f in files if f])
                    except (ValueError, csv.Error) as exc:
                        st.error(str(exc))
                    else:
                        st.rerun()


def load_flow():
    active=st.session_state.get('krx_import')
    if active and active.get('date')==_saved('kr_flow')['date']:
        return active
    return None


def get_snapshot(df, meta):
    try:
        flow = load_flow()
    except (ValueError, OSError) as exc:
        return {}, str(exc), None
    if not flow:
        return {}, 'KRX 종목별 순매수 CSV에서 외국인과 기관합계를 불러오세요.', None
    codes = df['ticker'].tolist()
    expected = hashlib.sha256((meta['date'] + '|' + ','.join(codes)).encode('utf-8')).hexdigest()
    if flow.get('date') != meta['date'] or flow.get('fingerprint') != expected:
        return {}, '거래대금과 수급의 기준일 또는 종목 구성이 달라 수급 표시를 보류합니다.', flow
    if not isinstance(flow.get('rows'), dict):
        return {}, '수급 데이터 형식이 올바르지 않습니다.', flow
    return flow['rows'], None, flow


def prepare():
    """두 메뉴가 사용하는 하나의, 검증된 종목별 원자료."""
    try:
        frame, meta = load_top()
        records, issue, flow = get_snapshot(frame, meta)
    except (ValueError, KeyError, OSError, json.JSONDecodeError) as exc:
        st.error(f'원자료 오류: {exc}')
        return None
    source=meta.get('source','출처 미확인')
    st.caption(f'**{meta["date"]}** 종가 · {source.split(" (")[0]} · 거래대금 순위')
    # A successful pipeline is not proof of same-day data freshness.
    try:
        days_behind=(datetime.now(ZoneInfo('Asia/Seoul')).date()-date.fromisoformat(meta['date'])).days
        from scripts.kr_sessions import session
        if days_behind>0 and session(datetime.now(ZoneInfo('Asia/Seoul')).date()).isoformat()>meta['date']:
            st.warning(f'{days_behind}일 전 거래대금입니다. 당일 수급과 구분하세요.')
    except (KeyError,TypeError,ValueError):
        st.warning('TOP200 자료 기준일 확인 실패')
    if issue:
        if issue.startswith('KRX 종목별 순매수 CSV'):
            st.caption('수급 미연결 · ‘수급 연결’에서 외국인·기관 CSV를 적용하세요.')
        else:
            st.warning(issue)
    elif flow:
        st.caption(f'수급 기준일 **{flow["date"]}** · {flow.get("source", "출처 미확인")} · 수집시각 {flow.get("collected_at_kst", "-")}')
        st.caption(f'수급 확인 {flow.get("complete_codes", 0)}/200종목 · 미확인 {200 - flow.get("complete_codes", 0)}종목')
        if flow.get('errors'):
            with st.expander('수집 오류 상세'):
                for error in flow['errors'][:50]:
                    st.text(str(error)[:180])

    def mapped(key):
        return pd.to_numeric(frame['ticker'].map(lambda code: (records.get(code) or {}).get(key)), errors='coerce')

    # 원 단위 값을 유지한 채 판정한 뒤 화면에 표시할 때만 억 단위로 반올림한다.
    foreign = mapped('foreign_net_krw')
    institution = mapped('institution_net_krw')
    personal = mapped('individual_net_krw')
    frame['수급 출처'] = flow.get('source') if flow and not issue else None
    frame['거래대금 기준일'] = meta['date']
    frame['수급 기준일'] = frame['ticker'].map(lambda code: (records.get(code) or {}).get('date'))
    valid_date = frame['수급 기준일'].eq(meta['date'])
    foreign = foreign.where(valid_date)
    institution = institution.where(valid_date)
    personal = personal.where(valid_date)
    traded = frame['traded_krw']
    paired = foreign.notna() & institution.notna()

    frame['확인상태'] = '미수집'
    frame.loc[foreign.notna() | institution.notna(), '확인상태'] = '일부 확인'
    frame.loc[paired, '확인상태'] = '확인'
    frame['수급 분류'] = '미확인'
    frame.loc[paired, '수급 분류'] = '혼조/보합'
    frame.loc[paired & (foreign > 0) & (institution > 0), '수급 분류'] = '동반 순매수'
    frame.loc[paired & (foreign < 0) & (institution < 0), '수급 분류'] = '동반 순매도'

    frame['거래대금(억)'] = (traded / 100_000_000).round(2)
    frame[MONEY_FIELDS[0]] = (foreign / 100_000_000).round(2)
    frame[MONEY_FIELDS[1]] = (institution / 100_000_000).round(2)
    frame[MONEY_FIELDS[2]] = (personal / 100_000_000).round(2)
    frame['수급 합계(억)'] = ((foreign + institution).where(paired) / 100_000_000).round(2)
    frame['외국인 강도(%)'] = (foreign / traded * 100).round(2)
    frame['기관 강도(%)'] = (institution / traded * 100).round(2)
    frame['수급강도(%)'] = ((foreign + institution).where(paired) / traded * 100).round(2)
    return frame


def _as_100m(value):
    return '자료 없음' if value is None else f'{value / 100_000_000:+,.1f}억'


def _summary_data():
    """요약은 금액 집계용 순수 계산 모듈을 공유하고, 미검증 스냅샷은 숨긴다."""
    try:
        meta = _saved('kr_flow')
        flow = load_flow()
        if flow is None:
            return None, None, 'KRX 종목별 순매수 CSV 연결 대기 중입니다.'
        summary = summarize_snapshot(meta, flow)
        return summary, flow, None
    except (ValueError, KeyError, OSError, TypeError, json.JSONDecodeError) as exc:
        return None, None, f'수급 요약 계산 보류: {exc}'


def _market_table(summary):
    rows = []
    for key, label in MARKET_NAMES.items():
        m = summary['metrics'][key]
        rows.append({
            '구분': label,
            '종목 수': m['target_count'],
            '확인 종목': m['paired_count'],
            '외국인(억)': None if m['foreign_net_krw'] is None else round(m['foreign_net_krw'] / 1e8, 1),
            '기관(억)': None if m['institution_net_krw'] is None else round(m['institution_net_krw'] / 1e8, 1),
            '합산 수급강도(%)': None if m['joint_strength_pct'] is None else round(m['joint_strength_pct'], 2),
            '동반 순매수': m['both_buy_count'],
            '동반 순매도': m['both_sell_count'],
            '확산도(%p)': None if m['diffusion_pct'] is None else round(m['diffusion_pct'], 1),
        })
    return pd.DataFrame(rows)


def show_flow_signals(meta=None, market='ALL'):
    """자금 흐름 페이지에서만 호출하는 표본 수급 분석. 기존 함수명은 유지."""
    summary, flow, issue = _summary_data()
    if issue:
        st.warning(issue)
        return
    m = summary['metrics'][market]
    st.markdown(f'### {MARKET_NAMES[market]} · 수급강도와 매수 확산도')
    if not m['paired_count']:
        st.info('분석 가능한 외국인·기관 수급 금액이 아직 없습니다.')
        return
    if m['coverage_pct'] < 95 or m['turnover_coverage_pct'] < 98:
        st.warning(f'수급 자료 부분 누락: {m["paired_count"]}/{m["target_count"]}종목, 거래대금 커버리지 {m["turnover_coverage_pct"]:.1f}%. 추세 해석에 주의하세요.')

    cols = st.columns(4)
    cols[0].metric('외국인 순매수', _as_100m(m['foreign_net_krw']))
    cols[1].metric('기관 순매수', _as_100m(m['institution_net_krw']))
    cols[2].metric('합산 수급강도', f'{m["joint_strength_pct"]:+.2f}%')
    cols[3].metric('동반 매수 / 매도', f'{m["both_buy_count"]} / {m["both_sell_count"]}종목')
    note('강도 = 확인 종목들의 순매수 합계 ÷ 동일 종목들의 거래대금 합계 × 100. 확산도 = (외국인·기관 동반 순매수 수 − 동반 순매도 수) ÷ 수급 확인 종목 수 × 100.')

    fig = go.Figure()
    fig.add_bar(x=['외국인', '기관', '합산'], y=[m['foreign_strength_pct'], m['institution_strength_pct'], m['joint_strength_pct']],
                marker_color=['#57badd', '#efb96a', '#8bcfa7'])
    fig.add_hline(y=0, line_color='#8b9caa', line_width=1)
    fig.update_layout(height=235, margin=dict(l=10, r=10, t=12, b=10), yaxis_title='순매수 / 거래대금 (%)',
                      paper_bgcolor='#101a28', plot_bgcolor='#101a28', font=dict(color='#e5edf6'))
    st.plotly_chart(fig, use_container_width=True,config={'scrollZoom':False,'displayModeBar':False})
    if m['joint_strength_pct'] > 0 and m['diffusion_pct'] < 0:
        st.info('자금 합계는 순매수지만 동반 순매도 종목이 더 많습니다. 매수가 소수 종목에 집중됐을 가능성을 점검하세요.')
    elif m['joint_strength_pct'] < 0 and m['diffusion_pct'] > 0:
        st.info('동반 매수 종목이 더 많아도 거래대금이 큰 종목의 순매도가 합산 수급을 누를 수 있습니다.')

    history = merge_history(flow.get('history'), summary)
    valid = valid_history(history, market)
    o5, o20 = rolling_strength(history, market, 5), rolling_strength(history, market, 20)
    st.markdown('#### 누적 수급강도 관찰 (5·20개 유효 수집일)')
    left, right = st.columns(2)
    left.metric('5개 유효일', f'{o5["pct"]:+.2f}%' if o5 else '자료 축적 중')
    right.metric('20개 유효일', f'{o20["pct"]:+.2f}%' if o20 else '자료 축적 중')
    if not o5 or not o20:
        note(f'유효 거래일 {len(valid)}개. 필요한 관측일이 쌓이지 않으면 계산하지 않습니다. 표본은 날마다 바뀌며 결측일은 보간하지 않습니다.', short=f'유효 거래일 {len(valid)}개')
    else:
        note(f'5개 − 20개 수급강도 차이: {o5["pct"] - o20["pct"]:+.2f}%p · 매매 신호가 아닌 관찰용 지표', short=f'5개 − 20개 수급강도 {o5["pct"] - o20["pct"]:+.2f}%p')
    if len(valid) >= 5:
        dates, v5, v20 = [], [], []
        for n in range(5, len(valid) + 1):
            segment = valid[:n]
            dates.append(segment[-1]['date'])
            x5, x20 = rolling_strength(segment, market, 5), rolling_strength(segment, market, 20)
            v5.append(x5['pct'] if x5 else None)
            v20.append(x20['pct'] if x20 else None)
        chart = go.Figure()
        chart.add_scatter(x=dates, y=v5, name='5개 유효일', mode='lines+markers', line=dict(color='#70cbe0'))
        if any(x is not None for x in v20):
            chart.add_scatter(x=dates, y=v20, name='20개 유효일', mode='lines+markers', line=dict(color='#f4bd62'))
        chart.add_hline(y=0, line_color='#8b9caa', line_width=1)
        chart.update_layout(height=270, margin=dict(l=10, r=10, t=12, b=10), yaxis_title='합산 수급강도 (%)',
                            paper_bgcolor='#101a28', plot_bgcolor='#101a28', font=dict(color='#e5edf6'))
        st.plotly_chart(chart, use_container_width=True,config={'scrollZoom':False,'displayModeBar':False})
    note('시장 전체 KRX 수급이 아닌 매일 바뀌는 TOP200 종목 표본. 선물 계약과 거래대금은 표본 집계에서 제외합니다.')


def cashflow():
    """시장 전체 자금 흐름을 우선 표시하고 TOP200은 표본 비교로만 제공."""
    note('시장 전체와 TOP200 표본의 집계 범위가 다릅니다. 표본 수급은 KRX CSV 기준입니다.')
    from dashboard_quality import saved
    from krx_market_ui import show_market_import,show_market_values
    day=saved('kr_flow').get('date')
    market_view, sample_view, import_view=st.tabs(['시장 전체','TOP200 표본','자료 연결'])
    with import_view:
        from krx_connect_ui import connections
        if day and not st.session_state.get('portal_snapshot'):
            connections(saved('kr_flow'))
            show_market_import(day)
            csv_panel()
        else:
            st.info('KRX 확정 자료를 선택하면 원본 CSV를 연결할 수 있습니다.')
    with market_view:
        from kis_activity_ui import flows,funds
        flows()
        funds()
        if not show_market_values(day):
            pass
        history=saved('pulse_breadth')
        if history:
            values=pd.DataFrame([{'기준일':k, **{m:round(v[m][4]/1e8,1) for m in ('KOSPI','KOSDAQ')}} for k,v in sorted(history.items())])
            st.subheader('KRX 주식 거래대금 추이 · 억원')
            note('거래 규모만 표시합니다. 투자자별 순매수 방향은 알 수 없습니다.', short='거래 규모만 확인 · 순매수 미확인')
            chart=values.set_index('기준일')
            chart.index=pd.to_datetime(chart.index)
            import plotly.graph_objects as go
            fig=go.Figure()
            for col,color in zip(chart.columns,['#84b5ff','#68e3c6']):
                fig.add_scatter(x=chart.index,y=chart[col],name=col,mode='lines',
                                line=dict(color=color,width=2))
            lo=float(chart.min().min()); hi=float(chart.max().max())
            pad=max((hi-lo)*0.1,1)
            fig.update_layout(height=285,margin=dict(l=10,r=10,t=12,b=10),
                              yaxis=dict(range=[lo-pad,hi+pad],title='억원'),
                              paper_bgcolor='#101a28',plot_bgcolor='#101a28',
                              font=dict(color='#e5edf6'))
            st.plotly_chart(fig,use_container_width=True,config={'scrollZoom':False,'displayModeBar':False})
            st.download_button('시장별 거래대금 CSV',values.to_csv(index=False).encode('utf-8-sig'),'market_turnover.csv','text/csv')
    with sample_view:
        note('표본 합계는 시장 전체 수급과 다르며, 두 자료는 서로 다른 거래일일 수 있습니다.')
        summary, flow, issue = _summary_data()
        if issue:
            st.warning(issue)
        else:
            table = _market_table(summary)
            st.dataframe(table, hide_index=True, use_container_width=True)
            st.download_button('📥 TOP200 표본 시장별 수급 CSV',
                               table.to_csv(index=False).encode('utf-8-sig'),
                               'miner_top200_market_flow.csv', mime='text/csv',
                               key='miner_market_flow_csv')
            choice = st.selectbox('표본 상세', ['전체 TOP200', 'KOSPI 표본', 'KOSDAQ 표본'],
                                  key='miner_market_flow_scope')
            selected = {'전체 TOP200': 'ALL', 'KOSPI 표본': 'KOSPI',
                        'KOSDAQ 표본': 'KOSDAQ'}[choice]
            show_flow_signals(market=selected)
    note('선물 명목금액은 현물 순매수에 합산하지 않습니다.')




def show_unified_top200():
    """Combined traded-value ranking, independent of legacy maedong investor flow panel."""
    with st.container():
        st.subheader('KRX + NXT 통합 거래대금 순위')
        try:
            meta = _saved('kr_flow')
            info = meta.get('unified') or {}
            nxt = _saved('nxt_trades_eod')
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            st.warning(f'통합 원자료를 확인할 수 없습니다: {exc}')
            return
        source_day = meta.get('date') or '미확인'
        nxt_day = nxt.get('date') or '미확인'
        note(f'KRX 자료일 {source_day} · NXT 최신 수집일 {nxt_day} · 통합은 동일 거래일 자료만 사용', short=f'KRX {source_day} · NXT {nxt_day}')
        if info.get('status') != 'verified_partial_nxt_sessions' or info.get('date') != source_day:
            st.info('통합 거래대금 순위 대기 중: 같은 거래일의 KRX 전 종목 시세와 NXT 기록이 모두 확보되면 자동 계산합니다. 현재 KRX 수급 순위는 아래에서 별도 조회할 수 있습니다.')
            if info.get('reason'):
                st.warning('통합 자료 검증 보류: ' + str(info['reason']))
            return
        rows = info.get('top200') or []
        df = pd.DataFrame(rows)
        required = {'ticker','name','market','close','krx_traded_krw','nxt_traded_krw','traded_krw'}
        if len(df) != 200 or not required.issubset(df.columns):
            st.warning('통합 TOP 200 원자료가 불완전합니다.')
            return
        df.insert(0, '통합 순위', range(1, len(df)+1))
        for col in ('krx_traded_krw','nxt_traded_krw','traded_krw'):
            df[col] = pd.to_numeric(df[col], errors='coerce')
        if df[['krx_traded_krw','nxt_traded_krw','traded_krw']].isna().any().any():
            st.warning('통합 TOP 200 숫자 변환 실패')
            return
        if (df['ticker'].duplicated().any() or not df['traded_krw'].is_monotonic_decreasing
            or (df[['krx_traded_krw','nxt_traded_krw']]<0).any().any()
            or (df['traded_krw']!=df['krx_traded_krw']+df['nxt_traded_krw']).any()
            or info.get('source_nxt_day')!=source_day):
            st.warning('날짜·중복·순위·합산 검증 실패로 통합 표를 숨겼습니다.')
            return
        df['거래 기준일']=source_day
        df['KRX 거래대금(억)'] = (df['krx_traded_krw']/1e8).round(1)
        df['NXT 거래대금(억)'] = (df['nxt_traded_krw']/1e8).round(1)
        df['통합 거래대금(억)'] = (df['traded_krw']/1e8).round(1)
        selected_market = st.selectbox('통합 순위 시장', ['전체','KOSPI','KOSDAQ'], key='miner_unified_market')
        if selected_market != '전체':
            df = df.loc[df['market'].eq(selected_market)]
        term = st.text_input('통합 순위 종목명·코드 검색', key='miner_unified_search').strip()
        if term:
            df = df.loc[df['name'].str.contains(term, case=False, regex=False, na=False) |
                        df['ticker'].str.contains(term, case=False, regex=False, na=False)]
        cols = ['통합 순위','name','ticker','market','close','KRX 거래대금(억)',
                'NXT 거래대금(억)','통합 거래대금(억)','거래 기준일']
        show_n = st.selectbox('표시 행수', [50, 100, 200], key='miner_unified_rows')
        st.dataframe(df[cols].head(show_n), hide_index=True, use_container_width=True)
        st.download_button('📥 통합 TOP 200 CSV', df[cols].to_csv(index=False).encode('utf-8-sig'),
                           file_name='miner_combined_top200.csv', mime='text/csv',
                           key='miner_combined_top200_csv')
        note('순위는 KRX 전체 주식 + NXT 정규·종가매매 거래대금 기준. NXT 대량·바스켓은 아직 제외됩니다. '
                   '외국인·기관 종목별 순매수는 KRX 자료여서 통합 거래대금으로 나누어 수급강도를 계산하지 않습니다.')


def _clear_top():
    st.session_state.update(topmarket='전체',miner_top200_class='전체',miner_flow_sort='거래대금 순위',
                            miner_top200_search='',earnings_screen='전체',top_columns='요약')


def top200():
    """종목 발굴용 스크리너: 시장 오실레이터 반복 출력 없이 검색·필터·랭킹만."""
    from kis_ui import granted,config
    if granted(config()):
        live,krx,combined,imports=st.tabs(['한투 순위','KRX 순위','KRX + NXT','수급 연결'])
        with live:
            from kis_activity_ui import ranking
            ranking()
    else:
        krx, combined, imports = st.tabs(['KRX 순위','KRX + NXT','수급 연결'])
    with combined:
        show_unified_top200()
    with imports:
        csv_panel()
    with krx:
        return _screen_top()


def _screen_top():
    frame = prepare()
    if frame is None:
        return

    with st.container(horizontal=True,vertical_alignment='bottom'):
        term=st.text_input('종목명 또는 코드',placeholder='삼성전자, 005930',key='miner_top200_search').strip()
        st.button('초기화',icon=':material/restart_alt:',key='top_reset',on_click=_clear_top)
    keys=('topmarket','miner_top200_class','miner_flow_sort','earnings_screen')
    active=[str(st.session_state[k]) for k in keys if st.session_state.get(k) not in (None,'전체','거래대금 순위')]
    with st.expander('시장·수급·실적 필터 및 정렬'+('　·　'+' / '.join(active) if active else '')):
        a, b, c = st.columns(3)
        advanced = st.container()
    with a:
        market = st.selectbox('시장', ['전체', 'KOSPI', 'KOSDAQ'], key='topmarket')
    with b:
        classification = st.selectbox('수급 조건', ['전체', '동반 순매수', '동반 순매도', '혼조/보합', '미확인'], key='miner_top200_class')
    with c:
        sort_choice = st.selectbox('정렬', ['거래대금 순위', '합산 수급강도', '외국인 강도', '기관 강도', '외국인 순매수', '기관 순매수'], key='miner_flow_sort')
    if market != '전체':
        frame = frame[frame['market'].eq(market)]
    # 0원은 실제 값으로 유지하고, 미수집 종목은 별도 필터로만 남긴다.
    if classification != '전체':
        if classification == '미확인':
            frame = frame[frame['확인상태'].ne('확인')]
        else:
            frame = frame[frame['수급 분류'].eq(classification)]
    if term:
        frame = frame[frame['name'].str.contains(term, regex=False, case=False, na=False) |
                      frame['ticker'].str.contains(term, regex=False, na=False)]

    from quarter_fundamentals_ui import get_financials, op_value
    financials=get_financials() or {}
    statements=financials.get('rows',{})
    if financials:
        advanced.caption(f"실적 비교 분기 {financials['target_period']} · 기준일까지 공시된 동일 분기만 적용")
    def report(row):
        rec=statements.get(row['ticker'],{})
        day=rec.get('filing_date')
        if rec.get('status') not in ('ok','partial') or not day or day>row['거래대금 기준일']:
            return {}
        return rec
    reports=frame.apply(report,axis=1) if len(frame) else pd.Series(index=frame.index,dtype=object)
    for title,field in [('공시분기','period'),('공시일','filing_date'),('매출 YoY(%)','revenue_yoy_pct'),('매출 QoQ(%)','revenue_qoq_pct'),('이익률 QoQ(%p)','margin_qoq_pp')]:
        frame[title]=reports.map(lambda rec:rec.get(field))
    frame['영업이익 YoY']=reports.map(lambda r:op_value(r,'yoy'))
    frame['영업이익 QoQ']=reports.map(lambda r:op_value(r,'qoq'))
    scope=advanced.selectbox('최근 공시 실적 조건 · OpenDART',['전체','매출·영업이익 동반 증가','영업이익 전분기 증가','영업이익 흑자전환','비교 자료 부족'],key='earnings_screen')
    if scope!='전체':
        def match(rec):
            q=rec.get('op_qoq_pct')
            y=rec.get('op_yoy_pct')
            rev=rec.get('revenue_qoq_pct')
            annual=rec.get('revenue_yoy_pct')
            if scope=='영업이익 흑자전환': return rec.get('op_qoq_status')=='흑자전환'
            if scope=='영업이익 전분기 증가': return q is not None and q>0
            if scope=='비교 자료 부족': return rec.get('status')!='ok'
            return all(x is not None and x>0 for x in (q,y,rev,annual))
        frame=frame.loc[reports.map(match).astype(bool)]
    advanced.caption('동반 증가는 매출과 영업이익이 전년 동기·전분기 대비 모두 증가한 경우입니다. 흑자전환은 전분기 기준이며 누락 수치는 0으로 채우지 않습니다. 종목별 공시분기를 확인하세요.')
    n_matched = int(frame['확인상태'].eq('확인').sum())
    n_both_buy = int(frame['수급 분류'].eq('동반 순매수').sum())
    n_both_sell = int(frame['수급 분류'].eq('동반 순매도').sum())
    if n_matched:
        c1, c2, c3 = st.columns(3)
        c1.metric('현재 필터 종목', f'{len(frame)}개')
        c2.metric('외국인·기관 동반 매수', f'{n_both_buy}개')
        c3.metric('동반 매도', f'{n_both_sell}개')
        note(f'금액 확인 {n_matched}개 · 수급강도는 개별 종목 순매수 합계 ÷ 해당 종목 거래대금 × 100 (매매 신호 아님)', short=f'금액 확인 {n_matched}개')
    else:
        st.write(f'검색 결과 **{len(frame)}개**　·　외국인·기관 수급 미확인')

    sort_col = {
        '합산 수급강도': '수급강도(%)',
        '외국인 강도': '외국인 강도(%)',
        '기관 강도': '기관 강도(%)',
        '외국인 순매수': '외국인 순매수(억)',
        '기관 순매수': '기관 순매수(억)',
    }.get(sort_choice)
    if sort_col:
        frame = frame.sort_values(sort_col, ascending=False, na_position='last', kind='stable')
    # 정렬 및 검색해도 최초 TOP200 거래대금 순위는 그대로 보존한다.
    cols = ['순위', 'name', 'ticker', 'market', 'close', '거래대금(억)', '거래대금 기준일', '공시분기','공시일','매출 YoY(%)','매출 QoQ(%)','영업이익 YoY','영업이익 QoQ','이익률 QoQ(%p)', '수급 기준일', '수급 출처', '확인상태',
            '외국인 순매수(억)', '기관 순매수(억)', '개인 순매수(억)', '수급 합계(억)', '외국인 강도(%)',
            '기관 강도(%)', '수급강도(%)', '수급 분류']
    if frame.empty:
        st.info('조건에 맞는 종목이 없습니다. 검색어나 필터를 바꿔 주세요.')
        return
    choices={row.ticker:f'{row.name} · {row.ticker}' for row in frame.itertuples(index=False)}
    with st.container(horizontal=True,vertical_alignment='bottom'):
        code=st.selectbox('검색 결과에서 종목 선택',list(choices),format_func=choices.get,key='top_pick')
        if st.button('종목분석',key='top_jump',icon=':material/arrow_forward:'):
            return code
    section=st.radio('표 구성',['요약','실적','수급','전체 열'],horizontal=True,key='top_columns')
    first=['순위','name']
    views={
        '요약':first+['거래대금(억)','close','market','ticker','확인상태','거래대금 기준일'],
        '실적':first+cols[7:15]+['ticker'],
        '수급':first+['확인상태','외국인 순매수(억)','기관 순매수(억)','개인 순매수(억)','수급강도(%)','수급 분류','수급 기준일','수급 출처','ticker'],
        '전체 열':cols,
    }
    show_n=st.selectbox('표시 행수',[50,100,200],key='miner_top200_rows')
    st.dataframe(frame[views[section]].head(show_n),hide_index=True,width='stretch',
                 column_config={'name':st.column_config.TextColumn('종목명',pinned=True),'ticker':'종목코드',
                                'market':'시장','close':st.column_config.NumberColumn('종가',format='localized')})
    st.download_button('필터 결과 전체 열 CSV', frame[cols].to_csv(index=False).encode('utf-8-sig'),
                       'miner_flow_top200.csv', mime='text/csv', key='miner_top200_csv',on_click='ignore')
    note('표와 다운로드에는 현재 필터를 적용합니다. CSV에는 전체 열을 담습니다.')
