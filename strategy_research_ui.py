"""Miner H1/H2 실험: 계속 누적되는 라이브 원장 + 과거 일회성 실험 스냅샷.

라이브 원장은 매일 KRX 수집(scripts/krx_technicals.py)이 새 H1 신호를
탐지해 data/kr_top_technicals.json 안에 내장하고, 같은 내용이
data/h1_h2_events.json에도 저장된다. 과거 스냅샷은 2026-11-02
GitHub Actions 실행 기록 기준이다. 실전 매수 신호가 아니다.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st
from dashboard_notes import note

H1_URL = 'https://github.com/rhdwk3690-cmd/-/actions/runs/41295046516'
H2_URL = 'https://github.com/rhdwk3690-cmd/-/actions/runs/41411600077'

# Only 60- and 20-exchange-session mature event samples, not trading portfolio returns.
# H1 verified-financial-data group is the fair descriptive baseline for H2.
# (period, session, group, signals, mature, mean_net_pct, median_net_pct,
#  win_pct, mean_mae_pct, return_p10_pct)
RESULTS = [
 ('2022~2024',20,'H1 전체',57,56,-0.879,-3.592,46.43,-15.111,-24.787),
 ('2022~2024',20,'H1 재무확인',57,56,-0.879,-3.592,46.43,-15.111,-24.787),
 ('2022~2024',20,'H2-A 매출성장',31,30,-2.763,-7.370,43.33,-14.403,-20.320),
 ('2022~2024',20,'H2-B 이익률개선',24,24,-1.219,-6.002,41.67,-15.186,-21.137),
 ('2022~2024',20,'H2-C 동시충족',18,18,-3.434,-10.189,38.89,-14.867,-20.776),
 ('2022~2024',60,'H1 전체',57,55,-2.816,-9.854,40.00,-22.372,-35.966),
 ('2022~2024',60,'H1 재무확인',57,55,-2.816,-9.854,40.00,-22.372,-35.966),
 ('2022~2024',60,'H2-A 매출성장',31,30,-4.940,-6.661,43.33,-21.794,-34.042),
 ('2022~2024',60,'H2-B 이익률개선',24,24,-1.780,0.202,50.00,-20.310,-34.835),
 ('2022~2024',60,'H2-C 동시충족',18,18,0.819,1.522,55.56,-19.323,-34.306),
 ('2025~2026',20,'H1 전체',86,81,6.296,4.342,56.79,-11.062,-18.777),
 ('2025~2026',20,'H1 재무확인',78,73,6.096,4.342,54.79,-11.407,-18.629),
 ('2025~2026',20,'H2-A 매출성장',50,45,6.384,6.273,60.00,-12.626,-17.688),
 ('2025~2026',20,'H2-B 이익률개선',41,38,11.339,9.213,65.79,-10.934,-16.425),
 ('2025~2026',20,'H2-C 동시충족',34,31,9.630,7.048,64.52,-12.037,-16.107),
 ('2025~2026',60,'H1 전체',86,78,16.751,6.923,64.10,-16.951,-29.261),
 ('2025~2026',60,'H1 재무확인',78,70,17.781,7.560,61.43,-17.623,-28.349),
 ('2025~2026',60,'H2-A 매출성장',50,44,21.460,4.850,61.36,-19.712,-27.829),
 ('2025~2026',60,'H2-B 이익률개선',41,37,23.088,13.055,70.27,-15.722,-27.766),
 ('2025~2026',60,'H2-C 동시충족',34,30,25.412,14.710,66.67,-17.080,-27.702),
]
COLUMNS = ['기간','거래일','실험군','발생 신호','평가 완료','평균 순수익률(%)','중앙값(%)',
           '승률(%)','평균 최대역행(MAE,%)','하위 10% 수익률(%)']


def _load_ledger():
    """라이브 원장: 내장본(kr_top_technicals.json) 우선, 없으면 이벤트 파일."""
    base = Path(__file__).resolve().parent / 'data'
    for path, key in ((base / 'kr_top_technicals.json', 'h1_h2'),
                      (base / 'h1_h2_events.json', None)):
        try:
            obj = json.loads(path.read_text(encoding='utf-8'))
            ledger = obj.get(key) if key else obj
            if isinstance(ledger, dict) and isinstance(ledger.get('events'), list):
                return ledger
        except (OSError, ValueError, AttributeError):
            continue
    return None


def _h2_label(event):
    if event.get('h2_c'):
        return 'H2-C 동시충족'
    if event.get('h2_a'):
        return 'H2-A 매출성장'
    if event.get('h2_b'):
        return 'H2-B 이익률개선'
    if event.get('h2_a') is False:
        return 'H1만 (재무 확인)'
    return 'H1만 (재무 미확인)'


def render_live_ledger():
    """계속 누적되는 H1/H2 실험 대상 종목과 진행 중/완료 결과."""
    st.markdown('#### 계속 실험 원장 · 실험 대상 종목')
    ledger = _load_ledger()
    if not ledger or not ledger['events']:
        st.info('아직 누적된 라이브 신호가 없습니다. 매일 장 마감 후 KRX 수집이 '
                '새 H1 신호를 탐지해 여기에 종목별로 쌓습니다. '
                '(과거 일회성 실험은 종목별 목록이 저장돼 있지 않아 아래 집계만 표시합니다.)')
        st.caption('선정 기준: H1 = 유동성 상위 200종목 중 55일 돌파 + 건전한 조정 조건 · '
                   'H2-A = 분기 매출 YoY 10% 이상 · H2-B = 영업이익률 YoY +2%p 이상 · '
                   'H2-C = 두 조건 동시 충족 · 진입은 신호일 다음 거래일 시가')
        return
    events = ledger['events']
    done20 = sum(e['outcomes']['20']['status'] == 'mature' for e in events)
    done60 = sum(e['outcomes']['60']['status'] == 'mature' for e in events)
    st.caption(f"기준일 {ledger.get('asof') or '—'} · 누적 신호 {len(events)}건 · "
               f"20거래일 평가 완료 {done20}건 · 60거래일 평가 완료 {done60}건 · "
               f"라이브 기록 시작 {ledger.get('live_start') or '—'}")
    summary = ledger.get('summary') or []
    if summary:
        frame = pd.DataFrame(summary).rename(columns={
            'horizon': '평가 기간(거래일)', 'group': '실험군', 'signals': '신호',
            'mature': '평가 완료', 'mean_net_pct': '평균 순수익률(%)',
            'median_net_pct': '중앙값(%)', 'win_pct': '승률(%)'})
        st.dataframe(frame, hide_index=True, width='stretch')
    rows = []
    for e in events:
        row = {'신호일': e['signal_date'], '종목': e['name'], '코드': e['code'],
               '시장': e['market'], '구분': _h2_label(e),
               '매출 YoY(%)': e.get('revenue_yoy_pct'),
               '이익률 변화(%p)': e.get('margin_yoy_pp'),
               '실적 공시일': e.get('dart_filing_date'),
               '진입일': e['outcomes']['20'].get('entry_date'),
               '진입 시가': e['outcomes']['20'].get('entry_open')}
        for horizon in (20, 60):
            out = e['outcomes'][str(horizon)]
            row[f'{horizon}일 상태'] = {'mature': '완료', 'pending': '진행 중',
                                       'halted_or_missing': '거래 공백·제외',
                                       'corporate_action_or_price_gap': '기업행사·제외'
                                       }.get(out['status'], out['status'])
            row[f'{horizon}일 수익률(%)'] = out.get('return_net_pct')
        rows.append(row)
    frame = pd.DataFrame(rows)
    st.dataframe(frame, hide_index=True, width='stretch')
    st.download_button('📥 H1/H2 계속 실험 원장 CSV',
                       frame.to_csv(index=False).encode('utf-8-sig'),
                       file_name='miner_h1_h2_events.csv', mime='text/csv',
                       key='miner_h1_h2_events_csv')
    st.caption('재무 미확인은 조건 불충족이 아니라 신호일 이전 공시 실적을 '
               '확인할 수 없었다는 뜻입니다. 수익률은 편도 비용 0.15% 가정, '
               '기업행사·거래 공백 이벤트는 제외로 표시합니다.')


def render():
    note('가치 × 추세 · H1/H2 계속 실험 · 실전 매수 신호 아님 · 매일 장 마감 후 새 신호 누적', short='가치 × 추세 · 계속 실험')
    note('H1: 건전한 조정 후 돌파 / H2-A: 분기 매출 YoY 10% 이상 / H2-B: 영업이익률 YoY +2%p 이상 / H2-C: 두 조건 동시 충족')
    render_live_ledger()
    st.markdown('#### 과거 일회성 실험 (2026-11-02 스냅샷)')

    data = pd.DataFrame(RESULTS, columns=COLUMNS)
    period = st.selectbox('실험 기간', ['2025~2026','2022~2024'], key='miner_research_period')
    horizon = st.radio('진입 후 평가 기간', [20,60], horizontal=True, format_func=lambda x:f'{x}거래일', key='miner_research_horizon')
    view = data.loc[(data['기간']==period)&(data['거래일']==horizon)].copy()
    baseline = view.loc[view['실험군']=='H1 재무확인'].iloc[0]
    st.caption(f'비교 기준: 재무자료가 확인된 H1 이벤트 {int(baseline["평가 완료"])}건 · 그룹 사이에 종목/날짜 중복 가능')
    a,b,c = st.columns(3)
    a.metric('기준 H1 평균 순수익률', f'{baseline["평균 순수익률(%)"]:+.2f}%')
    b.metric('기준 H1 승률', f'{baseline["승률(%)"]:.1f}%')
    c.metric('선택 기간 재무 확인', f'{int(baseline["발생 신호"])} / {int(view.loc[view["실험군"]=="H1 전체","발생 신호"].iloc[0])}')
    view['기준 대비 평균(%p)']=(view['평균 순수익률(%)']-baseline['평균 순수익률(%)']).round(3)
    view['기준 대비 중앙값(%p)']=(view['중앙값(%)']-baseline['중앙값(%)']).round(3)
    view['미평가 건수']=view['발생 신호']-view['평가 완료']
    note('차이는 선택한 기간의 H1 재무확인 그룹 대비입니다. 미평가 건수는 수익률 집계에서 제외됩니다.')
    chart = view.loc[view['실험군'].isin(['H1 재무확인','H2-A 매출성장','H2-B 이익률개선','H2-C 동시충족']),
                     ['실험군','평균 순수익률(%)']].set_index('실험군')
    st.markdown('#### 진입 후 평균 수익률 비교')
    st.bar_chart(chart, horizontal=True, height=250)
    st.dataframe(view.drop(columns=['기간','거래일']), hide_index=True, width='stretch')
    st.download_button('📥 전체 H1/H2 연구 요약 CSV', data.to_csv(index=False).encode('utf-8-sig'),
                       file_name='miner_h1_h2_study_snapshot_20261102.csv', mime='text/csv',key='miner_study_snapshot_csv')
    st.markdown(f'[H1 과거 전종목 실험 원본]({H1_URL}) · [H2 OpenDART 실험 원본]({H2_URL})')

    with st.expander('실험 규칙·해석 시 주의할 점', expanded=False):
        st.markdown('''- **H1**은 당시 20거래일 평균 거래대금 기준 매일 다시 선정한 유동성 상위 200종목의 55일 돌파 중, 선행 상승과 조정 폭·변동성 수축을 만족한 사건입니다.
- **H2-A**: 가장 최근 확인된 분기 매출 전년 동기 대비 10% 이상 성장.
- **H2-B**: 가장 최근 확인된 분기 영업이익률 전년 동기 대비 2%p 이상 개선.
- **H2-C**: 위 두 조건 모두 만족.
- 진입은 신호일 **다음 거래일 시가**, 평가 수익은 20·60거래일 후 종가, 비용은 편도 0.15% 가정.
- 원천 가격은 완전 수정주가가 아닙니다. 기업행사·거래중단으로 평가 불가한 이벤트를 제외한 평균에는 선택편향이 남을 수 있습니다.
- OpenDART는 **공시 접수일을 필터링**하지만, 현재 조회된 과거 재무 수치에는 이후의 정정이 반영됐을 수 있습니다.
- 2025~2026년 구간은 H1 연구 때 이미 살펴본 데이터로 **완전히 독립된 미사용 검증 구간이 아닙니다**.
- 사건별 평균과 최대 역행(MAE)은 **포트폴리오 CAGR·MDD·실전 손익비가 아닙니다**.
- 컨센서스 서프라이즈·전망 상향·거래비중 조절·실제 손절 전략은 아직 검증하지 않았습니다.''')
    st.warning('실험 가설을 비교하기 위한 연구 화면입니다. 과거 수익률만으로 매수 후보 또는 실제 매매 신호를 제공하지 않습니다.')
