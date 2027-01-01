"""Read KOSPI 200 night bars only. No order, balance or account APIs."""
from datetime import date, datetime, time, timedelta
from threading import Lock
from time import monotonic
import re

from scripts.kis_quotes import HOST, QuoteError
from scripts.night_quote import KST, validate

URL = HOST + '/uapi/domestic-futureoption/v1/quotations/inquire-time-fuopchartprice'


if __package__:
    from . import kr_sessions as sessions_kr
else:
    import kr_sessions as sessions_kr

def session_start(now):
    day = now.date() if now.hour >= 18 else now.date() - timedelta(days=1)
    day = sessions_kr.session(day)
    return day


def session_end(day):
    return datetime.combine(day + timedelta(days=1), time(6), KST)


def front(day):
    # The expiring contract is no longer traded in the Thursday night session.
    for month in (3, 6, 9, 12):
        first = date(day.year, month, 1)
        if day < first + timedelta(days=7 + (3-first.weekday()) % 7):
            return f'{day.year}{month:02d}'
    return f'{day.year+1}03'


def params(day, now):
    end = min(now, session_end(day))
    # KIS CM references the evening date; 01:30 the next day is 253000.
    hour = end.hour + (24 if end.date() > day else 0)
    return dict(FID_COND_MRKT_DIV_CODE='CM', FID_INPUT_ISCD='A01'+front(day)[-3:],
                FID_HOUR_CLS_CODE='60', FID_PW_DATA_INCU_YN='Y',
                FID_FAKE_TICK_INCU_YN='N', FID_INPUT_DATE_1=day.strftime('%Y%m%d'),
                FID_INPUT_HOUR_1=f'{hour:02d}{end:%M%S}')


def request(feed, key, secret, query):
    with feed.lock:
        feed._auth(key, secret)
        return feed._request(URL, params=query, headers={
            'authorization':'Bearer '+feed.token, 'appkey':key, 'appsecret':secret,
            'tr_id':'FHKIF03020200', 'custtype':'P',
            'content-type':'application/json; charset=utf-8'})


def bars(body, day, now):
    meta = body.get('output1') or {}
    if isinstance(meta, list):
        meta = meta[0] if len(meta)==1 else {}
    month = front(day)
    symbol = 'A01' + month[-3:]
    reported = str(meta.get('futs_shrn_iscd') or '').strip()
    # Some replies use the exchange short code (December is C).
    exchange = symbol[:4] + ('C' if month.endswith('12') else month[-1]) + '000'
    if reported and reported not in (symbol, exchange):
        raise QuoteError('한투 야간선물 월물 불일치')
    rows = body.get('output2') or []
    if not isinstance(rows, list):
        raise QuoteError('한투 야간 분봉 형식 확인 필요')
    out = {}
    for bar in rows:
        if not bar or bar.get('stck_bsop_date') != day.strftime('%Y%m%d'):
            continue
        clock = str(bar.get('stck_cntg_hour') or '').strip()
        if not re.fullmatch('[0-9]{6}', clock):
            continue
        h, m, s = (int(clock[i:i+2]) for i in (0, 2, 4))
        if h <= 6:
            h += 24
        if h < 18 or h > 30 or m > 59 or s > 59:
            continue
        stamp = datetime.combine(day, time(), KST) + timedelta(hours=h, minutes=m, seconds=s)
        if stamp > min(now, session_end(day)):
            continue
        if not re.fullmatch(r'[0-9]+(?:\.0+)?', str(bar.get('cntg_vol','')).strip()):
            continue
        if float(bar['cntg_vol']) <= 0:
            continue
        row = dict(출처='KRX', 시장구분='야간', 상품명='코스피200선물', 결제월=month,
                   체결시각=stamp.strftime('%Y-%m-%d %H:%M:%S'), 체결가=str(bar['futs_prpr']))
        item = validate(row, now)
        if stamp in out and item['price'] != out[stamp]['price']:
            raise QuoteError('한투 야간 분봉 중복 확인 필요')
        out[stamp] = item
    # The header is the latest quote, even when requesting historical bars.
    # Only show a comparison when its price agrees with the latest returned bar.
    ordered = [out[t] for t in sorted(out)]
    if ordered and reported and day == session_start(now):
        try:
            ref = float(meta['futs_prdy_clpr'])
            if 0 < ref < 100000 and float(meta['futs_prpr']) == ordered[-1]['price']:
                ordered[-1]['reference'] = ref
        except (KeyError, TypeError, ValueError):
            pass
    return ordered


class NightBook:
    """One shared, bounded series per credential version; no secrets stored here."""
    def __init__(self):
        self.lock = Lock()
        self.rows = []
        self.until = 0
        self.state = None
        self.problem = ''

    def read(self, call, now):
        day = session_start(now)
        active = now < session_end(day)
        with self.lock:
            if self.state == (day, active) and monotonic() < self.until:
                return self.rows, self.problem
            self.state = (day, active)
            self.problem = ''
            ttl = 55 if active else 1800
            try:
                fresh = bars(call(params(day, now)), day, now)
                # After a holiday only use explicitly dated historical bars.
                if not fresh and not active and not self.rows:
                    prior = session_start(datetime.combine(day, time(12), KST))
                    fresh = bars(call(params(prior, now)), prior, now)
                if not fresh:
                    raise QuoteError('한투 야간선물 · 해당 회차 분봉 대기')
                if self.rows and fresh[-1]['stamp'] < self.rows[-1]['stamp']:
                    raise QuoteError('한투 야간선물 · 이전 시각 응답')
                if self.rows and self.rows[-1]['start'] == fresh[-1]['start']:
                    combined = {q['stamp']:q for q in self.rows + fresh}
                    fresh = [combined[t] for t in sorted(combined)][-721:]
                self.rows = fresh
                if fresh[-1]['start'] != day:
                    self.problem = '최근 회차 미확인'
                elif not active and session_end(day)-fresh[-1]['stamp'] > timedelta(minutes=10):
                    self.problem = '마감 부근 분봉 미확인'
            except QuoteError as exc:
                self.problem = str(exc)
            except Exception:
                self.problem = '한투 야간선물 · 분봉 검증 보류'
            if self.problem:
                ttl = 65 if active else 300
            self.until = monotonic() + ttl
            return self.rows, self.problem
