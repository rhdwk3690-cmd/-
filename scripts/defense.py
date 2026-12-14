"""Long-only positions weighted against gross assets. Account amounts are in 만원."""
import math
from datetime import date
from .sector_themes import BASKETS

THEME = {code:group for group,codes in BASKETS.items() for code in codes}


def limits(equity,peak,day_pct,dd_pct):
    if (not all(math.isfinite(x) for x in (equity,peak,day_pct,dd_pct))
            or equity<=0 or peak<0 or 0<peak<equity or not 0<day_pct<=100 or not 0<dd_pct<=100):
        raise ValueError('순자산과 경고선을 확인하세요. 고점은 현재 순자산 이상이어야 합니다. 모르면 0으로 두세요.')
    daily=equity*day_pct/100
    remaining=equity-peak*(1-dd_pct/100) if peak else None
    if remaining is not None and abs(remaining)<1e-9:
        remaining=0.
    return dict(daily=daily,remaining=remaining,budget=daily if peak==0 else min(daily,max(0,remaining)),
                drawdown=(equity/peak-1)*100 if peak else None)


def stress(weights,chosen,equity,loan,gap,sector_gap,session,cap):
    if (not weights or any(not math.isfinite(w) or w<=0 for w in weights.values())
            or not math.isclose(sum(weights.values()),1,abs_tol=1e-8)
            or not all(math.isfinite(x) for x in (equity,loan,gap,sector_gap,session,cap))
            or equity<=0 or loan<0 or cap<0 or not all(0<=x<=100 for x in (gap,sector_gap,session))):
        raise ValueError('계좌 금액·비중과 하락 가정을 확인하세요.')
    rows=[]
    for t,w in weights.items():
        if t=='CASH':
            continue
        value=(equity+loan)*w
        opening=value*(sector_gap if t in chosen else gap)/100
        extra=(value-opening)*session/100
        rows.append(dict(ticker=t,weight=w,value=value,opening=opening,extra=extra,loss=opening+extra))
    opening=sum(r['opening'] for r in rows)
    loss=sum(r['loss'] for r in rows)
    return dict(opening=opening,loss=loss,extra=loss-opening,left=cap-loss,net=equity-loss,
                exposure=sum(r['value'] for r in rows)/equity,
                rows=sorted(rows,key=lambda r:-r['loss']))


def replay(data,calendar,weights,today):
    """Stop at the first discontinuity for any holding. Never reweight around a missing stock."""
    hist=data.get('history') or {}
    keys=sorted(hist)
    anchor=data.get('date')
    ordered=sorted(calendar)
    if (data.get('unit')!='ppm' or data.get('source')!='KRX Open API' or not keys
            or anchor!=keys[-1] or not ordered or anchor!=ordered[-1]
            or date.fromisoformat(anchor)>today or keys!=ordered[-len(keys):] or len(ordered)<=len(keys)):
        raise ValueError('KRX 지수와 시나리오 자료의 날짜가 맞지 않습니다.')
    symbols={t:t[:6] for t in weights if t!='CASH'}
    if not symbols:
        raise ValueError('주식 비중이 없습니다.')
    markets=data['markets']
    missing=[t for t,c in symbols.items() if markets.get(c) not in ('KOSPI','KOSDAQ')
             or t!=c+('.KS' if markets[c]=='KOSPI' else '.KQ')]
    if missing:
        raise ValueError('KRX 분석 범위 밖 · '+', '.join(missing))
    pairs=[]
    for d in reversed(keys):
        row=hist[d]
        if any(c not in row for c in symbols.values()):
            break
        if any(len(row[c])!=2 or any(type(v)!=int or not -1_000_000<v<1_000_000 for v in row[c])
               for c in symbols.values()):
            raise ValueError('KRX 수익률 범위 확인 필요')
        pairs.append((d,{t:[v/1_000_000 for v in row[c]] for t,c in symbols.items()}))
    if len(pairs)<5:
        raise ValueError('거래 공백이나 기준가 변경으로 공통 거래일이 5일 미만입니다.')
    return ordered[-len(pairs)-1],list(reversed(pairs))


def cash_floor(gross,cash,loss,cap):
    """Hold borrowing fixed and scale all equity positions by the same factor."""
    if (not all(math.isfinite(x) for x in (gross,cash,loss,cap))
        or gross<=0 or not 0<=cash<=1 or min(loss,cap)<0 or loss>gross*(1-cash)+1e-7):
        raise ValueError('현금 기준 계산 입력값을 확인하세요.')
    if cap==0 or loss==0 or cash==1:
        return None
    exact=max(0.,1-(1-cash)*cap/loss)
    floor=math.ceil(exact*1000-1e-10)/1000
    target=max(floor,cash)
    after=loss*(1-target)/(1-cash)
    return dict(floor=floor,target=target,extra=(target-cash)*gross,after=after)
