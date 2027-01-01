"""Completed KIS trading sessions only. No account data or persistent writes."""
from datetime import date, datetime, time, timedelta
from scripts.kis_quotes import KST, QuoteError
from scripts.kis_activity import amount, dated, fetch, expanded_rank


class CloseMismatch(QuoteError):
    """The ranking and the latest daily quote disagree."""


if __package__:
    from . import kr_sessions as sessions_kr
else:
    import kr_sessions as sessions_kr

def broker_day(now):
    now = now.astimezone(KST)
    day = now.date() - timedelta(days=int(now.time() < time(15, 40)))
    day = sessions_kr.session(day)
    return day.isoformat()


def common_day(raw, cutoff):
    end = date.fromisoformat(cutoff)
    latest = {max(d for d, _ in dated(raw[m], end)) for m in ('KOSPI','KOSDAQ')}
    if len(latest) != 1 or (end - date.fromisoformat(min(latest))).days > 5:
        raise QuoteError('두 시장의 마감일 대조 대기')
    return latest.pop()


def closing_rank(call, now, day, market='0000', limit=200):
    def scoped(kind, params, *args):
        if kind == 'rank':
            params = dict(params, FID_INPUT_ISCD=market)
        return call(kind, params, *args)
    rows, stamp = fetch(scoped,'rank','',now,{})
    if stamp != day:
        raise QuoteError('거래대금 순위 일자 확인 대기')
    if len(rows) == 30:
        rows = expanded_rank(scoped, rows, day, now, limit=limit)
    if len(rows) < limit:
        raise QuoteError('거래대금 순위 부족')
    return rows[:limit]


def technical(call, stock, days, index):
    from scripts.krx_technicals import metrics
    data = call('bars',dict(FID_COND_MRKT_DIV_CODE='J',FID_INPUT_ISCD=stock['ticker'],
        FID_INPUT_DATE_1=days[0].replace('-',''), FID_INPUT_DATE_2=days[-1].replace('-',''),
        FID_PERIOD_DIV_CODE='D',FID_ORG_ADJ_PRC='1'))
    records = dict(dated(data['output2'],date.fromisoformat(days[-1])))
    last=records.get(days[-1])
    if last is None:
        raise CloseMismatch('순위 기준일 일봉 누락')
    if amount(last['stck_clpr'])!=stock['close'] or amount(last['acml_tr_pbmn'])!=stock['traded_krw']:
        raise CloseMismatch('순위와 일봉 불일치')
    if sorted(records) != days:
        return dict(issue='90일 시세 부족 또는 거래 공백')
    bars=[]
    for d in days:
        row=records[d]
        h,l,c,delta=[amount(row[f]) for f in ('stck_hgpr','stck_lwpr','stck_clpr','prdy_vrss')]
        sign={'1':1,'2':1,'3':0,'4':-1,'5':-1}[str(row['prdy_vrss_sign'])]
        if not 0<l<=c<=h or amount(row['acml_vol'])<=0 or (sign==0) != (delta==0):
            raise ValueError('invalid bar')
        bars.append((h,l,c,sign*abs(delta)))
    return metrics(bars,[index[d][stock['market']][0] for d in days])
