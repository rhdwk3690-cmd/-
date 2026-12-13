"""Session-only KRX MDCSTAT024 CSV import. No external writes."""
import csv
import hashlib
import io
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from flow_signals import summarize_snapshot

FIELDS = ('foreign_net_krw', 'institution_net_krw', 'individual_net_krw')


def amount(raw):
    raw = raw.strip()
    if not re.fullmatch(r'[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)', raw):
        raise ValueError('원 단위 정수와 천 단위 쉼표만 허용합니다.')
    value = raw.replace(',', '')
    if len(value.lstrip('+-')) > 18:
        raise ValueError('거래 금액 또는 수량이 허용 범위를 초과했습니다.')
    return int(value)


def read_csv(raw, day):
    if len(raw) > 5_000_000:
        raise ValueError('CSV 파일은 각각 5MB 이하여야 합니다.')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        try:
            text = raw.decode('cp949')
        except UnicodeDecodeError as exc:
            raise ValueError('UTF-8 또는 CP949 형식의 KRX CSV를 선택하세요.') from exc
    lines = csv.reader(io.StringIO(text, newline=''), strict=True)
    header = [re.sub(r'[\s_()·-]', '', s) for s in next(lines, [])]
    def index(*keys):
        found = [j for j, col in enumerate(header) if col in keys]
        if len(found) != 1:
            raise ValueError(f'{keys[0]} 열을 확인하세요. KRX 원 단위 CSV가 필요합니다.')
        return found[0]
    ticker = index('종목코드', '단축코드')
    dates = [j for j, col in enumerate(header) if col in ('일자','거래일','기준일','날짜')]
    money = [index('거래대금'+k, k+'거래대금', '거래대금'+k+'원', k+'거래대금원')
             for k in ('매도','매수','순매수')]
    result = {}
    for n, row in enumerate(lines, 2):
        if not row:
            continue
        if len(row) != len(header):
            raise ValueError(f'{n}행 열 개수 오류')
        if any(re.sub(r'[-./]', '', row[j].strip()) != day.replace('-', '') for j in dates):
            raise ValueError(f'{n}행 기준일 불일치')
        code = row[ticker].strip().removeprefix('A').zfill(6)
        if not re.fullmatch('[0-9]{4}[0-9A-Z][0-9]', code) or code == '000000' or code in result:
            raise ValueError(f'{n}행 종목코드 중복 또는 형식 오류')
        sell, buy, net = (amount(row[j]) for j in money)
        if min(sell, buy) < 0 or buy - sell != net:
            raise ValueError(f'{n}행 매수·매도와 순매수 금액 불일치')
        result[code] = (net, max(sell, buy))
    if not result:
        raise ValueError('CSV에 자료가 없습니다.')
    return result


def build(ranking, files):
    day = ranking['date']
    tables = [read_csv(raw, day) for raw in files]
    if len(tables) not in (2, 3) or any(t in tables[:j] for j, t in enumerate(tables)):
        raise ValueError('외국인·기관합계 파일을 구분해 주세요. 개인은 선택입니다.')
    codes = [r['ticker'] for r in ranking['top200']]
    rows = {}
    count = 0
    for stock in ranking['top200']:
        code = stock['ticker']
        record = {'date': day, 'individual_net_krw': None}
        for field, table in zip(FIELDS, tables):
            net, gross = table.get(code, (None, 0))
            if gross > stock['traded_krw']:
                raise ValueError(f'{code} 매매액이 거래대금을 초과합니다. 거래일·시장·단위를 확인하세요.')
            record[field] = net
        count += all(record[k] is not None for k in FIELDS[:2])
        if any(record[k] is not None for k in FIELDS):
            rows[code] = record
    if not count:
        raise ValueError('외국인과 기관이 모두 확인된 TOP200 종목이 없습니다.')
    flow = dict(date=day, rows=rows, source='사용자 제공 KRX CSV · 거래일·주체·단위는 사용자 확인',
                fingerprint=hashlib.sha256((day+'|'+','.join(codes)).encode()).hexdigest(),
                complete_codes=count, published_codes=len(rows), target_codes=len(codes),
                status='complete' if count == 200 else 'partial', errors=[], history=[],
                collected_at_kst=datetime.now(ZoneInfo('Asia/Seoul')).isoformat(timespec='seconds'))
    flow['summary'] = summarize_snapshot(ranking, flow)
    return flow
