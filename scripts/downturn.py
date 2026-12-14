"""Observations only. No order, allocation, journal or environment inputs."""
from math import isfinite
from .market_watch import evaluate


def participation(market, tech, dates):
    if (not isinstance(tech,dict) or tech.get('date')!=dates[-1] or tech.get('days')!=dates[-90:]
            or tech.get('source')!='KRX Open API'):
        return None
    group=tech.get('breadth50')
    r=group.get(market) if isinstance(group,dict) else None
    if not isinstance(r,dict):
        return None
    valid,active,above,prior=(r.get(k) for k in ('valid','active','above','prior'))
    if (any(type(x)!=int for x in (valid,active,above,prior)) or not 350<=valid<=active
            or valid*10<7*active or not 0<=min(above,prior)<=max(above,prior)<=valid):
        return None
    return dict(valid=valid,now=100*above/valid,change=100*(above-prior)/valid)


def inspect(market,prices,width,qa,anchor,today,tech=None,rotation=None):
    base=evaluate(market,prices,width,qa,anchor,today)
    dates=sorted(prices)
    if len(dates)<200: raise ValueError('200거래일 미확보')
    bars=[prices[d][market] for d in dates[-200:]]
    closes=[x[0] for x in bars]
    volumes=[x[2] for x in bars[-21:]]
    if not all(type(v) in (float,int) and isfinite(v) and v>0 for v in closes+volumes):
        raise ValueError('지수 종가 또는 거래량 확인 필요')
    close=closes[-1]
    ma200=sum(closes)/200
    gap=100*(close/ma200-1)
    adv=[width[d][market] for d in dates[-25:]]
    def adr(rows):
        return 100*sum(r[0] for r in rows)/sum(r[1] for r in rows)
    current=adr(adv[-20:])
    change=current-adr(adv[:20])
    high=close>max(closes[-60:-1])
    rising=close>closes[-6]
    part=participation(market,tech,dates)
    contracting=part['change']<0 if part else None
    weak=change<0 and contracting
    divergence=(rising or high) and weak
    falling=100*adv[-1][1]/sum(adv[-1][:3])
    volume=20*volumes[-1]/sum(volumes[:-1])
    panic=close<=closes[-2]*.97 and falling>=80 and volume>=1.5
    recent=qa.get('ftd') in dates[-20:]
    rebound=(close>sum(closes[-20:])/20 and recent and change>0 and part['change']>0) if part else None
    old=None
    if rotation and rotation.get('date')==anchor and rotation.get('base')==dates[-6]:
        members=rotation[market]['members']
        peers=[x['rs'] for x in members if x['old'] and x['rs'] is not None]
        if 16<=len(peers)<=20 and all(isfinite(v) for v in peers):
            old=dict(lag=sum(v<0 for v in peers),valid=len(peers),
                     new=sum(bool(x['candidate']) for x in members))
    return dict(day=anchor,gap=gap,ma200=ma200,high=high,week=100*(close/closes[-6]-1),
                adr=current,delta=change,part=part,divergence=divergence,
                old=old,move=base['move'],falling=falling,volume=volume,panic=panic,
                recent=recent,above20=close>sum(closes[-20:])/20,rebound=rebound)
