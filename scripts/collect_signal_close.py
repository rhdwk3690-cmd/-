"""Collect a matching KRX close without waiting for the evening TOP200 job."""
from datetime import datetime, time, timedelta, date
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

DATA = Path(__file__).resolve().parents[1] / 'data'
KST = ZoneInfo('Asia/Seoul')
INDEX, WIDTH, RANK, LOG = ('krx_indices', 'pulse_breadth', 'kr_flow', 'kr_market_regime_journal')


if __package__:
    from . import kr_sessions as sessions_kr
else:
    import kr_sessions as sessions_kr

def target_day(now):
    # Check the prior session from 08:00 KST on the following calendar day.
    # Do not expect new closes for a weekend or a registered holiday.
    clock = now.astimezone(KST)
    day = clock.date() - timedelta(days=1)
    if clock.time() < time(8, 0):
        day -= timedelta(days=1)
    return sessions_kr.session(day).isoformat()


def read(root, name):
    return json.loads((root / (name+'.json')).read_text(encoding='utf-8'))


def rank_ok(rank, day):
    return (rank.get('date') == day and rank.get('status') == 'verified'
            and rank.get('date_quality') == 'official_requested_date'
            and len(rank.get('top200', [])) == 200)


def complete(root, day):
    indices, breadth = sorted(read(root, INDEX)), sorted(read(root, WIDTH))
    return (rank_ok(read(root, RANK), day)
            and indices[-1] == day and indices[-25:] == breadth[-25:]
            and any(r['date'] == day for r in read(root, LOG)['records']))


def official_rank(day, now):
    import requests
    from collect_kr_flow import official, build_unified_top200
    with requests.Session() as session:
        session.max_redirects = 0
        top, universe = official(day, os.environ['KRX_API_KEY'], session)
    return dict(date=day, collected_at_kst=now.isoformat(), status='verified', top200=top,
                date_quality='official_requested_date', source_url='https://data.krx.co.kr/',
                source='KRX Open API (authenticated daily stock trades)',
                verification={'universe_rule':'KRX 주식시장 STK/KSQ; ETF/ETN 제외'},
                unified=build_unified_top200(universe, day), market_flows={}, errors=[],
                notice='KRX daily stock turnover only. No investor net purchases.')


def collect(root, now):
    from krx_indices import fetch
    from pulse import breadth
    from collect_market_regime_journal import build_journal

    day = target_day(now)
    if complete(root, day):
        return '이미 반영'
    hist, width, rank, old = [read(root, n) for n in (INDEX, WIDTH, RANK, LOG)]
    last = [max(hist), max(width), rank.get('date') or '', *(r['date'] for r in old['records'])]
    if max(last) > day:
        raise ValueError('기존 자료보다 과거 날짜로 변경 불가')
    # Check missed weekdays in order, even when a fallback job has already
    # advanced one of the files. An empty pair may be a market holiday.
    anchor = min(max(hist), max(width))
    delta = (date.fromisoformat(day) - date.fromisoformat(anchor)).days
    if delta > 16:
        raise ValueError('장기 공백은 기존 이력 수집기로 먼저 복구해야 합니다')
    pending = None
    recovered = None
    for lag in range(delta-1, -1, -1):
        d = date.fromisoformat(day) - timedelta(days=lag)
        if not sessions_kr.trading(d):
            continue
        key = d.isoformat()
        pair = hist.get(key) or fetch(key)
        if not pair and key == day:
            pending = 'KRX 지수 미공개 또는 휴장'
            break
        stocks = width.get(key) or breadth(key)
        if not pair and not stocks:
            continue
        if not pair or not stocks:
            pending = f'{key} 지수·시장 폭 일부 대기'
            break
        hist[key], width[key] = pair, stocks
        recovered = key
    if pending:
        # The next session may already have closed when a delayed job starts.
        # Keep a newly recovered common day. Never relabel the saved history,
        # roll a newer file back or claim that today's target was published.
        if not recovered or recovered < max(last):
            return pending
        day = recovered
    hist = {k:hist[k] for k in sorted(hist)[-260:]}
    width = {k:width[k] for k in sorted(width)[-32:]}
    if not rank_ok(rank, day):
        rank = official_rank(day, now)
    if not rank_ok(rank, day) or max(hist) != day or max(width) != day:
        raise ValueError('지수·시장 폭·TOP200 기준일 불일치')
    journal = build_journal(hist, width, old, now)
    if not journal['records'] or journal['records'][-1]['date'] != day:
        raise ValueError('판정일 불일치')
    # GitHub publishes a single commit only after all four files pass.
    staged = {}
    for name, obj in ((INDEX,hist),(WIDTH,width),(RANK,rank),(LOG,journal)):
        if read(root, name) == obj:
            continue
        dest = root / (name+'.json')
        tmp = dest.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False,
                                  indent=2 if name in (RANK,LOG) else None)+'\n', encoding='utf-8')
        staged[dest] = tmp
    for dest, tmp in staged.items():
        os.replace(tmp, dest)
    return f'{day} 복구 완료 · {pending}' if pending else '검증 완료'


if __name__ == '__main__':
    now = datetime.now(KST)
    day = target_day(now)
    if '--check' in sys.argv:
        print(f'KRX target {day} at {now:%Y-%m-%d %H:%M} KST',file=sys.stderr)
        print('skip=' + str(complete(DATA, day)).lower())
    else:
        status = collect(DATA, now)
        message = f'{now:%Y-%m-%d %H:%M} KST · 목표일 {day} · {status} · 저장 지수 {max(read(DATA, INDEX))}'
        ready = complete(DATA, day)
        print(message if ready else '::warning title=KRX 마감 미반영::'+message)
        if not ready:
            message = '**미반영** · '+message+' · 이전 거래일 검증은 목표일 갱신과 별도입니다.'
        if os.getenv('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as out:
                print(message, file=out)
