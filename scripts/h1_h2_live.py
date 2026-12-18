"""H1/H2 계속 실험 원장(ledger): 새 H1 신호를 탐지해 누적 기록한다.

과거 일회성 실험(run_h0_h1.py, 2026-11-02 스냅샷)과 같은 정의를 쓴다.
- 유니버스: 신호일 직전 20거래일 평균 거래대금 20억원 초과, 상위 200종목
  (당일 거래대금은 순위에 쓰지 않는다)
- H0: 종가가 직전 55거래일 고점을 돌파하고 전일 종가는 그 전 55일 고점 이하
- H1: H0 + 선행 상승(25일 전 종가/125일 전 종가 -1 >= 25%)
  + 조정 폭 4~30% + 변동성 수축(최근 10일 폭 <= 이전 15일 폭의 85%)
- 같은 종목 H0 신호는 60거래일 쿨다운으로 중복 제거한다
- 진입: 신호일 다음 거래일 시가, 평가: 20/60거래일 후 종가, 편도 비용 0.15%
- H2: 신호일 이전에 공시된 가장 최근 분기 실적(기존 OpenDART 수집 파일
  data/kr_dart_quarters.json 재사용). H2-A 매출 YoY >= 10%,
  H2-B 영업이익률 YoY >= +2%p, H2-C 동시 충족. 4Q(연간-3Q 누적)는
  과거 실험과 같이 제외하고, 재무를 확인할 수 없으면 False가 아니라
  결측으로 남긴다.

자동 실행: 매일 도는 KRX 기술지표 수집(scripts/krx_technicals.py)이 이
모듈을 호출해 data/kr_top_technicals.json 안에 원장을 내장하고
data/h1_h2_events.json에도 같은 내용을 쓴다. 워크플로가 커밋하는 파일이
kr_top_technicals.json이라 원장은 그 파일로 누적된다.

수동 실행: KRX_API_KEY=... python scripts/h1_h2_live.py
자체 테스트: python scripts/h1_h2_live.py --selftest
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
EVENTS_PATH = DATA / 'h1_h2_events.json'
# 과거 실험 신호 구간(~2026-10-30) 다음부터 라이브 원장으로 기록한다.
LIVE_START = '2026-11-02'
HORIZONS = (20, 60)
COST_EACH_SIDE = 0.0015
COOLDOWN = 60
# bar = [high, low, close, delta, open, amount, name, market]
H, L, C, DELTA, O, AMT, NAME, MKT = range(8)


def _window(bars, t, start_back, end_back):
    """bars[t-start_back .. t-end_back] 전부 존재하면 리스트, 아니면 None."""
    out = bars[t - start_back:t - end_back + 1]
    if len(out) != start_back - end_back + 1 or any(b is None for b in out):
        return None
    return out


def detect_h0_h1(days, sessions):
    """신호 후보를 찾는다. sessions[i] = {code: bar} (days[i] 기준).

    반환: [{code,name,market,signal_date,day_index,liquidity_rank,
            pre_rally_pct,base_depth_pct,late_to_early_width,h1}]
    쿨다운은 여기서 적용하지 않는다(기존 원장과 합칠 때 적용).
    """
    # 종목별 시계열로 전치
    series = {}
    for i, day_quotes in enumerate(sessions):
        for code, bar in day_quotes.items():
            series.setdefault(code, [None] * len(days))[i] = bar
    candidates = []
    for t, day in enumerate(days):
        if day < LIVE_START or t < 125:
            continue
        # 유동성 순위: 직전 20거래일 평균 거래대금 (당일 제외)
        avg_amount = {}
        for code, bars in series.items():
            prev20 = _window(bars, t, 20, 1)
            if prev20 is None:
                continue
            avg = sum(b[AMT] for b in prev20) / 20
            today = bars[t]
            if avg > 2_000_000_000 and today is not None \
                    and today[C] > 0 and today[O] > 0 and today[AMT] > 0:
                avg_amount[code] = avg
        ranked = sorted(avg_amount, key=lambda c: -avg_amount[c])[:200]
        rank_of = {code: i + 1 for i, code in enumerate(ranked)}
        for code in ranked:
            bars = series[code]
            hist = _window(bars, t, 125, 0)
            if hist is None:
                continue
            today, prior = bars[t], bars[t - 1]
            high55_prev = max(b[H] for b in bars[t - 55:t])
            high55_prev_yest = max(b[H] for b in bars[t - 56:t - 1])
            if not (today[C] > high55_prev and prior[C] <= high55_prev_yest):
                continue
            base = bars[t - 25:t]
            base_hi = max(b[H] for b in base)
            base_lo = min(b[L] for b in base)
            recent = bars[t - 10:t]
            older = bars[t - 25:t - 10]
            late_width = max(b[H] for b in recent) / min(b[L] for b in recent) - 1
            early_width = max(b[H] for b in older) / min(b[L] for b in older) - 1
            pre_rally = bars[t - 25][C] / bars[t - 125][C] - 1
            base_depth = 1 - base_lo / base_hi
            h1 = (pre_rally >= 0.25 and 0.04 <= base_depth <= 0.30
                  and late_width >= 0 and early_width > 0
                  and late_width <= early_width * 0.85)
            candidates.append({
                'code': code, 'name': today[NAME], 'market': today[MKT],
                'signal_date': day, 'day_index': t,
                'liquidity_rank': rank_of[code],
                'pre_rally_pct': round(100 * pre_rally, 3),
                'base_depth_pct': round(100 * base_depth, 3),
                'late_to_early_width': round(late_width / early_width, 4)
                if early_width else None,
                'h1': bool(h1),
            })
    return candidates, series


def h2_flags(code, signal_date, dart_rows):
    """신호일 이전 공시된 최신 분기 실적으로 H2를 판정한다.

    재무를 확인할 수 없으면 플래그는 None(결측)이며 False로 대체하지 않는다.
    """
    out = {'h2_status': 'no_dart_row', 'dart_period': None,
           'dart_filing_date': None, 'revenue_yoy_pct': None,
           'margin_yoy_pp': None, 'h2_a': None, 'h2_b': None, 'h2_c': None}
    row = (dart_rows or {}).get(code)
    if not row or row.get('status') not in ('ok', 'partial'):
        return out
    out['dart_period'] = row.get('period')
    out['dart_filing_date'] = row.get('filing_date')
    if not row.get('filing_date') or row['filing_date'] >= signal_date:
        out['h2_status'] = 'filing_not_before_signal'
        return out
    if str(row.get('period') or '').endswith('Q4'):
        out['h2_status'] = 'q4_excluded'
        return out
    rev, margin = row.get('revenue_yoy_pct'), row.get('margin_yoy_pp')
    out['revenue_yoy_pct'], out['margin_yoy_pp'] = rev, margin
    if rev is None or margin is None:
        out['h2_status'] = 'missing_financials'
        return out
    out['h2_a'] = bool(rev >= 10)
    out['h2_b'] = bool(margin >= 2.0)
    out['h2_c'] = bool(out['h2_a'] and out['h2_b'])
    out['h2_status'] = 'observed'
    return out


def evaluate_outcome(days, bars, t, horizon):
    """신호일 t 기준 진입/평가. 과거 실험과 같은 규칙."""
    result = {'status': 'pending', 'entry_date': None, 'entry_open': None,
              'exit_date': None, 'return_net_pct': None, 'mae_pct': None}
    if t + 1 >= len(days):
        return result
    entry_bar = bars[t + 1]
    if entry_bar is None:
        result['status'] = 'halted_or_missing'
        return result
    result['entry_date'] = days[t + 1]
    result['entry_open'] = entry_bar[O]
    if t + 1 + horizon >= len(days):
        return result
    chunk = bars[t + 1:t + 2 + horizon]
    if any(b is None for b in chunk):
        result['status'] = 'halted_or_missing'
        return result
    prev_close = bars[t][C]
    for bar in chunk:
        implied_prev = bar[C] - bar[DELTA]
        if prev_close > 0 and (abs(bar[C] / prev_close - 1) > 0.34
                               or abs(implied_prev / prev_close - 1) > 0.08):
            result['status'] = 'corporate_action_or_price_gap'
            return result
        prev_close = bar[C]
    entry = entry_bar[O]
    exit_close = chunk[-1][C]
    result.update(
        status='mature', exit_date=days[t + 1 + horizon],
        return_net_pct=round(100 * ((exit_close * (1 - COST_EACH_SIDE))
                                    / (entry * (1 + COST_EACH_SIDE)) - 1), 5),
        mae_pct=round(min(0.0, 100 * (min(b[L] for b in chunk) / entry - 1)), 5))
    return result


def _summary(events):
    groups = {'H1 전체': lambda e: True,
              'H2-A 매출성장': lambda e: e.get('h2_a') is True,
              'H2-B 이익률개선': lambda e: e.get('h2_b') is True,
              'H2-C 동시충족': lambda e: e.get('h2_c') is True}
    rows = []
    for horizon in HORIZONS:
        for label, pick in groups.items():
            chosen = [e for e in events if pick(e)]
            mature = [e for e in chosen
                      if e['outcomes'][str(horizon)]['status'] == 'mature']
            rets = [e['outcomes'][str(horizon)]['return_net_pct'] for e in mature]
            rows.append({
                'horizon': horizon, 'group': label, 'signals': len(chosen),
                'mature': len(mature),
                'mean_net_pct': round(mean(rets), 3) if rets else None,
                'median_net_pct': round(median(rets), 3) if rets else None,
                'win_pct': round(100 * sum(r > 0 for r in rets) / len(rets), 2)
                if rets else None})
    return rows


def update_ledger(days, sessions, prev_events, dart_rows, recorded_at=None):
    """기존 원장에 새 H1 신호를 누적하고 진행 중 결과를 갱신한다."""
    recorded_at = recorded_at or datetime.now(ZoneInfo('Asia/Seoul')).date().isoformat()
    candidates, series = detect_h0_h1(days, sessions)
    day_index = {d: i for i, d in enumerate(days)}
    events = {}
    for event in prev_events or []:
        events[(event['code'], event['signal_date'])] = dict(event)
    # 쿨다운 기준: 기존 원장 신호 + 이번 스캔에서 채택한 H0 신호
    last_h0 = {}
    for (code, signal_date) in events:
        if signal_date in day_index:
            last_h0[code] = max(last_h0.get(code, -10 ** 9), day_index[signal_date])
    new_count = 0
    for cand in sorted(candidates, key=lambda c: (c['day_index'], c['code'])):
        code, t = cand['code'], cand['day_index']
        if t - last_h0.get(code, -10 ** 9) < COOLDOWN:
            continue
        last_h0[code] = t
        if not cand['h1'] or (code, cand['signal_date']) in events:
            continue
        event = {k: cand[k] for k in ('code', 'name', 'market', 'signal_date',
                                       'liquidity_rank', 'pre_rally_pct',
                                       'base_depth_pct', 'late_to_early_width')}
        event.update(h2_flags(code, cand['signal_date'], dart_rows))
        event['recorded_at'] = recorded_at
        event['outcomes'] = {}
        events[(code, cand['signal_date'])] = event
        new_count += 1
    # 결과 갱신: 시계열이 닿는 범위에서만 계산하고, 닿지 않으면 기존 상태 유지
    for event in events.values():
        t = day_index.get(event['signal_date'])
        bars = series.get(event['code'])
        outcomes = event.get('outcomes') or {}
        for horizon in HORIZONS:
            key = str(horizon)
            if t is not None and bars is not None:
                fresh = evaluate_outcome(days, bars, t, horizon)
                # 이미 확정된 결과는 데이터 구간이 밀려도 덮어쓰지 않는다
                if outcomes.get(key, {}).get('status') != 'mature' \
                        or fresh['status'] == 'mature':
                    outcomes[key] = fresh
            elif key not in outcomes:
                outcomes[key] = {'status': 'pending', 'entry_date': None,
                                 'entry_open': None, 'exit_date': None,
                                 'return_net_pct': None, 'mae_pct': None}
        event['outcomes'] = outcomes
    ordered = sorted(events.values(),
                     key=lambda e: (e['signal_date'], e['code']), reverse=True)
    return {
        'status': 'ok', 'live_start': LIVE_START,
        'asof': days[-1] if days else None, 'updated_at': recorded_at,
        'source': 'KRX Open API 일봉 + OpenDART 분기 실적(기존 수집 파일)',
        'new_signals': new_count, 'events': ordered,
        'summary': _summary(ordered),
    }


def load_dart_rows():
    try:
        obj = json.loads((DATA / 'kr_dart_quarters.json').read_text(encoding='utf-8'))
        return obj.get('rows') or {}
    except (OSError, ValueError, AttributeError):
        return {}


def load_prev_events():
    """내장 원장(kr_top_technicals.json)을 우선하고, 없으면 이벤트 파일."""
    for path, key in ((DATA / 'kr_top_technicals.json', 'h1_h2'),
                      (EVENTS_PATH, None)):
        try:
            obj = json.loads(path.read_text(encoding='utf-8'))
            ledger = obj.get(key) if key else obj
            if isinstance(ledger, dict) and isinstance(ledger.get('events'), list):
                return ledger['events']
        except (OSError, ValueError, AttributeError):
            continue
    return []


def write_events_file(ledger):
    EVENTS_PATH.write_text(
        json.dumps(ledger, ensure_ascii=False, allow_nan=False, indent=1) + '\n',
        encoding='utf-8')


def collect_and_update():
    """KRX 일봉을 받아 원장을 갱신한다(수동 실행 경로)."""
    try:
        from krx_technicals import load_day
    except ImportError:
        from scripts.krx_technicals import load_day
    indices = json.loads((DATA / 'krx_indices.json').read_text(encoding='utf-8'))
    days = sorted(indices)
    sessions = []
    for day in days:
        merged = {}
        for market in ('KOSPI', 'KOSDAQ'):
            merged.update(load_day(day, market))
        sessions.append(merged)
        print('OK', day, flush=True)
    ledger = update_ledger(days, sessions, load_prev_events(), load_dart_rows())
    write_events_file(ledger)
    print(f"H1/H2 원장: 기준일 {ledger['asof']} · 누적 {len(ledger['events'])}건"
          f" · 신규 {ledger['new_signals']}건")
    return ledger


def selftest():
    from datetime import date, timedelta
    days, day = [], date(2026, 5, 4)
    while len(days) < 260:
        if day.weekday() < 5:
            days.append(day.isoformat())
        day += timedelta(days=1)
    # LIVE_START 이후에 신호가 생기도록 날짜를 맞춘다
    shift = (date.fromisoformat(LIVE_START) - date.fromisoformat(days[201])).days
    days = [(date.fromisoformat(d) + timedelta(days=shift)).isoformat() for d in days]
    def price(i):
        # 선행 상승 -> 조정(베이스) -> 변동성 수축 -> 201일째 돌파
        if i < 150:
            return 60 + 0.82 * i
        if i < 176:
            return 183 - (i - 150) * 1.07
        if i < 201:
            return 155.2 + (i - 176) * 0.52
        if i == 201:
            return 185.0
        return 180 + (i - 202) * 0.05

    sessions = []
    for i in range(len(days)):
        quotes = {}
        for n in range(1, 9):
            code = f'{n:06d}'
            px, prev = price(i), price(i - 1) if i else price(0)
            quotes[code] = [px * 1.006, px * 0.994, px, px - prev, px,
                            5_000_000_000 if code == '000001' else 3_000_000_000,
                            'TEST', 'KOSPI']
        sessions.append(quotes)
    dart = {'000001': {'status': 'ok', 'period': '2026Q3',
                       'filing_date': '2026-01-01', 'revenue_yoy_pct': 15.0,
                       'margin_yoy_pp': 3.0}}
    ledger = update_ledger(days, sessions, [], dart, recorded_at='2026-12-18')
    assert ledger['events'], 'synthetic H1 signal expected'
    event = next(e for e in ledger['events'] if e['code'] == '000001')
    assert event['h2_c'] is True and event['signal_date'] >= LIVE_START
    assert event['outcomes']['20']['status'] == 'mature'
    assert event['outcomes']['60']['status'] == 'pending'
    # 재실행해도 중복 기록되지 않는다
    again = update_ledger(days, sessions, ledger['events'], dart,
                          recorded_at='2026-12-19')
    assert len(again['events']) == len(ledger['events'])
    assert again['new_signals'] == 0
    # 공시가 신호일 이후면 H2는 결측이지 False가 아니다
    late = h2_flags('000001', event['signal_date'],
                    {'000001': {**dart['000001'],
                                'filing_date': event['signal_date']}})
    assert late['h2_a'] is None and late['h2_status'] == 'filing_not_before_signal'
    # 당일 거래대금 폭증이 유동성 순위를 바꾸지 않는다
    sessions2 = [[dict(q) for q in [s]][0] for s in sessions]
    sessions2[201] = {k: list(v) for k, v in sessions[201].items()}
    sessions2[201]['000002'][AMT] = 10 ** 13
    cands, _ = detect_h0_h1(days, sessions2)
    ranks = {c['code']: c['liquidity_rank'] for c in cands
             if c['signal_date'] == days[201]}
    assert ranks.get('000001') == 1, ranks
    print('SELFTEST PASS: H1 탐지, H2 공시일 게이트, 중복 방지, 결과 평가, 당일 거래대금 누출 없음')


if __name__ == '__main__':
    import sys
    if '--selftest' in sys.argv:
        selftest()
    else:
        collect_and_update()
