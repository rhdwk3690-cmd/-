"""Server-side KIS index quotes. Two fixed HTTPS reads, no accounts or orders."""
from dataclasses import dataclass
from datetime import datetime, time as daytime
from hmac import compare_digest
from math import isfinite
from threading import Lock
from time import monotonic, sleep
from zoneinfo import ZoneInfo

import requests

KST = ZoneInfo('Asia/Seoul')
HOST = 'https://openapi.koreainvestment.com:9443'
QUOTES = HOST + '/uapi/domestic-stock/v1/quotations/'
CODES = ('0001', '1001')


class QuoteError(Exception):
    """Messages in this class must never contain a raw response or credential."""


@dataclass(frozen=True)
class Index:
    price: float
    change: float
    volume: int
    up: int
    flat: int
    down: int

    @property
    def divergence(self):
        return self.change > 0 and self.down > self.up


@dataclass(frozen=True)
class Snapshot:
    indices: tuple
    received: datetime
    sessions: tuple


def parse_index(row):
    if isinstance(row, list) and len(row) == 1:
        row = row[0]
    try:
        q = Index(float(row['bstp_nmix_prpr']), float(row['bstp_nmix_prdy_ctrt']),
                  int(str(row['acml_vol'])), int(str(row['ascn_issu_cnt'])),
                  int(str(row['stnr_issu_cnt'])), int(str(row['down_issu_cnt'])))
        if (not isfinite(q.price) or q.price <= 0 or not -100 < q.change < 100
                or q.volume <= 0 or min(q.up, q.flat, q.down) < 0
                or not 0 < q.up+q.flat+q.down <= 5000):
            raise ValueError
        return q
    except (KeyError, ValueError, TypeError, OverflowError):
        raise QuoteError('지수 또는 등락 종목 수 확인 대기') from None


def dates(rows, today):
    try:
        ds = [datetime.strptime(r['stck_bsop_date'], '%Y%m%d').date()
              for r in rows if r.get('stck_bsop_date') not in ('', '00000000', None)]
        if (not ds or any(d > today or d.weekday() > 4 for d in ds)
                or ds != sorted(set(ds), reverse=True)):
            return ()
        return tuple(d.isoformat() for d in reversed(ds))
    except (ValueError, AttributeError, TypeError, KeyError):
        return ()


if __package__:
    from . import kr_sessions as sessions_kr
else:
    import kr_sessions as sessions_kr

def market_window(now):
    return sessions_kr.trading(now.date()) and daytime(sessions_kr.LATE_OPEN.get(now.date(), 9)) <= now.time() < daytime(15, 31)


def provisional_adr(snapshot, breadth):
    """Only use the 19 preceding aligned KRX observations, never count today twice."""
    cal = snapshot.sessions
    if len(cal) < 20 or cal[-1] != snapshot.received.date().isoformat():
        return None
    before = sorted(d for d in breadth if d < cal[-1])[-19:]
    if tuple(before) != cal[-20:-1]:
        return None
    try:
        if len(snapshot.indices)!=2 or any(q.up+q.down+q.flat < 350 for q in snapshot.indices):
            return None
        if not 1400 <= sum(q.up+q.down+q.flat for q in snapshot.indices) <= 5000:
            return None
        old = [breadth[d][m][:3] for d in before for m in ('KOSPI', 'KOSDAQ')]
        if any(len(row)!=3 or any(type(x)!=int or x<0 for x in row) or sum(row)<350 for row in old):
            return None
        up = sum(a for a,_,_ in old) + sum(q.up for q in snapshot.indices)
        down = sum(b for _,b,_ in old) + sum(q.down for q in snapshot.indices)
        return round(100*up/down, 2) if down else None
    except (KeyError, TypeError, ValueError):
        return None


class Access:
    """Per-process attempt budget. Only the unlocking session receives a grant."""
    def __init__(self):
        self.lock = Lock()
        self.failed = []

    def verify(self, given, expected):
        with self.lock:
            t = monotonic()
            self.failed = [f for f in self.failed if t-f < 300]
            if len(self.failed) >= 5:
                return '잠시 후 다시 시도해 주세요. 5분 동안 최대 5회 입력할 수 있습니다.'
            if not compare_digest(given.encode(), expected.encode()):
                self.failed.append(t)
                return '전용 비밀번호를 확인해 주세요.'
            self.failed.clear()
            return ''


class Feed:
    """One token and one complete pair per interval, in RAM only."""
    def __init__(self):
        self.lock = Lock()
        self.token = None
        self.expires = self.issue_after = self.retry_after = self.poll_after = 0
        self.last = None
        self.problem = ''
        self.next_read = 0

    def _request(self, url, *, retry=True, **kwargs):
        auth = url == HOST + '/oauth2/tokenP'
        # Index and activity requests share a single lock and pacing clock.
        if not auth:
            gap = self.next_read-monotonic()
            if gap>0: sleep(gap)
            self.next_read = monotonic()+1.1
        try:
            r = requests.request('POST' if auth else 'GET', url, **kwargs,
                                 timeout=(3, 5), allow_redirects=False)
            self.next_read = monotonic()+1.1
            body = r.json()
            if not isinstance(body, dict):
                raise ValueError
            if r.status_code == 200 and (auth or body.get('rt_cd') == '0'):
                if url == QUOTES+'volume-rank':
                    body['_more']=r.headers.get('tr_cont','')
                return body
            code = body.get('msg_cd') or body.get('error_code')
            if not auth and retry and code == 'EGW00201':
                self.next_read = monotonic()+2.5
                return self._request(url,retry=False,**kwargs)
            if code in ('EGW00133', 'EGW00201'):
                raise QuoteError('한투 호출 제한 · 1분 후 재시도')
            if r.status_code == 401 or code in ('EGW00123', 'EGW00121'):
                self.token = None
            if auth:
                raise QuoteError('한투 인증 대기 · 실전투자 키와 발급 간격을 확인하세요.')
            raise QuoteError('한투 시세 조회 거절 · 서비스 신청과 시세 권한을 확인하세요.')
        except requests.RequestException:
            raise QuoteError('한투 연결 지연 · 1분 후 재시도') from None
        except (ValueError, TypeError):
            raise QuoteError('한투 응답 형식 확인 대기') from None

    def _auth(self, key, secret):
        t = monotonic()
        if self.token and t < self.expires:
            return
        if t < self.issue_after:
            raise QuoteError('한투 인증 재발급 대기')
        self.issue_after = t+61
        data = self._request(HOST+'/oauth2/tokenP', json={
            'grant_type':'client_credentials', 'appkey':key, 'appsecret':secret})
        lifetime = int(data['expires_in'])
        if not isinstance(data.get('access_token'), str) or not data['access_token'] or lifetime < 120:
            raise QuoteError('한투 인증 응답 확인 대기')
        self.token = data['access_token']
        self.expires = t + min(lifetime, 86400) - 90

    def _read(self, key, secret, code, now, daily):
        params = {'FID_COND_MRKT_DIV_CODE':'U', 'FID_INPUT_ISCD':code}
        if daily:
            params.update(FID_PERIOD_DIV_CODE='D', FID_INPUT_DATE_1=now.strftime('%Y%m%d'))
        url = QUOTES + ('inquire-index-daily-price' if daily else 'inquire-index-price')
        body = self._request(url, params=params, headers={
            'authorization':'Bearer '+self.token,'appkey':key,'appsecret':secret,
            'tr_id':'FHPUP02120000' if daily else 'FHPUP02100000','custtype':'P',
            'content-type':'application/json; charset=utf-8'})
        if daily:
            try:
                quote = parse_index(body.get('output1'))
            except QuoteError:
                # The dated endpoint may have only historical bars after hours.
                # Keep the undated fallback separate from all derived signals.
                return self._read(key, secret, code, now, False)
            return quote, dates(body.get('output2'),now.date())
        return parse_index(body['output']), ()

    def get(self, key, secret, refresh=False):
        with self.lock:
            now, t = datetime.now(KST), monotonic()
            if t < self.retry_after:
                return None, self.problem
            if self.last and self.last.received.date() == now.date() and (
                    t < self.poll_after or (not refresh and not market_window(now)
                    and not market_window(self.last.received)
                    and (now.hour < 9) == (self.last.received.hour < 9)
                    and (now-self.last.received).total_seconds() < 1800)):
                return self.last, ''
            try:
                self._auth(key, secret)
                daily = (not self.last or not self.last.sessions
                         or self.last.sessions[-1] != now.date().isoformat()
                         or not market_window(now) or not market_window(self.last.received))
                pair = [self._read(key, secret, code, now, daily) for code in CODES]
                calendar = self.last.sessions if not daily else (
                    pair[0][1] if pair[0][1] == pair[1][1] else ())
                end = datetime.now(KST)
                if end.date() != now.date() or monotonic()-t > 15:
                    raise QuoteError('두 지수의 조회 시차가 커서 표시를 보류합니다.')
                self.last = Snapshot(tuple(p[0] for p in pair), end, calendar)
                self.poll_after = monotonic() + (4 if market_window(now) else 15)
                self.problem = ''
                return self.last, ''
            except QuoteError as exc:
                self.problem = str(exc)
            except Exception:
                self.problem = '한투 응답 검증 보류 · 실전투자 설정을 확인하세요.'
            self.retry_after = monotonic() + 65
            # Keep the last dated snapshot for labelled fallback display.
            return self.last, self.problem


def pending_trend(snapshot, history):
    """Compare a fresh KIS print with preceding KRX closes, without changing history."""
    days = snapshot.sessions
    if len(days) < 20 or len(snapshot.indices) != 2 or days[-1] != snapshot.received.date().isoformat():
        return None
    prior = sorted(history)
    if len(prior) < 199 or tuple(prior[-19:]) != days[-20:-1]:
        return None
    out = []
    try:
        for market, q in zip(('KOSPI','KOSDAQ'), snapshot.indices):
            prices = [float(history[d][market][0]) for d in prior[-199:]] + [q.price]
            if any(not isfinite(v) or v<=0 for v in prices):
                return None
            if abs(100*(q.price/prices[-2]-1)-q.change) > .05:
                return None
            ma20,ma50,ma200 = [sum(prices[-n:])/n for n in (20,50,200)]
            out.append((ma20,ma50,ma200,sum((q.price>ma20,ma20>ma50,q.price>ma200,ma50>ma200))))
    except (TypeError, ValueError, IndexError, KeyError, OverflowError):
        return None
    return tuple(out)
