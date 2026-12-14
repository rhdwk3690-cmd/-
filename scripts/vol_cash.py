"""Lagged cash overlay on a fixed-share basket, with no position changes before the open."""
from datetime import date
import numpy as np
import pandas as pd

HOLD='그대로 보유'
FIX='현금 30% 유지'
SLOW='20일 변동성'
FAST='5·20일 변동성'
COMBO='5·20·60일 + ATR'
MATCH='평균 현금 고정¹'
MODES=(SLOW,FAST,COMBO)
WARM=60


def inputs(data,calendar,weights,today):
    days=data['days']
    if (data['source']!='KRX Open API' or data['unit']!='ppm' or not days or days[-1]!=data['date']
            or days!=sorted(calendar)[-len(days):] or date.fromisoformat(days[-1])>today):
        raise ValueError('KRX 자료 날짜 불일치')
    if not np.isclose(sum(weights.values()),1,atol=1e-8,rtol=0) or any(v<=0 or not np.isfinite(v) for v in weights.values()):
        raise ValueError('비중 합계 오류')
    tickers=[k for k in weights if k!='CASH']
    if not tickers:
        raise ValueError('주식 비중 필요')
    w=np.array([weights[k] for k in tickers])
    rows=[]
    start=0
    for t in tickers:
        code=t[:6]
        m=data['markets'].get(code)
        if m not in ('KOSPI','KOSDAQ') or t!=code+('.KS' if m=='KOSPI' else '.KQ'):
            raise ValueError('KRX 시세 범위 밖 · '+t)
        seq=data['rows'][code]
        if len(seq)!=len(days):
            raise ValueError('종목별 날짜 불일치')
        start=max(start,max((i+1 for i,v in enumerate(seq) if v is None),default=0))
        rows.append(seq)
    if len(days)-start<WARM+20:
        raise ValueError('거래 공백이나 기준가 변경 이후 공통 수익률 80일 이상 필요')
    arr=np.asarray([x[start:] for x in rows],dtype=float).transpose(1,0,2)/1e6
    if (arr.shape[-1]!=3 or not np.isfinite(arr).all() or (np.abs(arr[:,:,:2])>=1).any()
            or (arr[:,:,2]+2e-6<np.abs(arr[:,:,:2]).max(axis=2)).any()):
        raise ValueError('수익률·진폭 확인 필요')
    return pd.to_datetime(days[start:]),w,arr


def wilder(tr,n):
    out=np.full_like(tr,np.nan)
    out[n-1]=tr[:n].mean(axis=0)
    for i in range(n,len(tr)):
        out[i]=((n-1)*out[i-1]+tr[i])/n
    return out


def signals(days,w,arr,target=.03):
    # Position sizes are set once at the last warm-up close, then allowed to drift.
    # Reconstruct historical prices in units of their value at that anchor.
    gap,close,tr=arr.transpose(2,0,1)
    prices=(1+close).cumprod(axis=0)
    prices=prices/prices[WARM-1]
    prev=prices/(1+close)
    begin=prev@w
    basket=prices@w
    r=pd.Series(basket/begin-1,index=days)
    # Basket volatility includes covariance between holdings.
    vols=[r.rolling(n).std(ddof=1).to_numpy() for n in (5,20,60)]
    short,long=[wilder(prev*tr,n)@w/basket for n in (14,60)]
    v5,v20,v60=vols
    high=np.maximum(v5,v20)
    caut=np.maximum.reduce([high,v60,high*short/np.maximum(long,1e-12)])
    # Each entry i uses only data up to i-1 close.
    targets={label:np.minimum(w.sum(),target/np.maximum(v[WARM-1:-1],1e-12))
             for label,v in zip(MODES,[v20,high,caut])}
    info=pd.DataFrame(dict(sigma5=v5,sigma20=v20,sigma60=v60,atr14=short,atr60=long),index=days).shift(1)
    return ((prev*(1+gap))@w/begin-1)[WARM:],r.to_numpy()[WARM:],targets,info.iloc[WARM:]


def trade(gap,close,start,targets,fee):
    """Self-financing. Both cost and fraction traded reference the opening mark."""
    stock,cash=start,1-start
    rows=[]
    for i,(g,r) in enumerate(zip(gap,close)):
        yesterday=stock+cash
        marked=stock*(1+g)
        nav=marked+cash
        trade_value=0.
        if targets is not None:
            target=targets[i]
            delta=nav*target-marked
            trade_value=delta/(1+np.sign(delta)*fee*target)
        cost=abs(trade_value)*fee
        cash-=trade_value+cost
        stock=(marked+trade_value)*(1+r)/(1+g)
        end=stock+cash
        if end<=0 or cash < -1e-8 or stock < -1e-8:
            raise ValueError('비정상 계좌 경로')
        rows.append((end,end/yesterday-1,nav/yesterday-1,cash/(nav-cost),abs(trade_value)/nav,cost/yesterday))
    return pd.DataFrame(rows,columns=['nav','daily','gap','cash','turn','cost'])


def events(base,window=5,drop=.03,bounce=.03):
    # Always reserve all five subsequent sessions, including when the rebound fails.
    i=0
    spans=[]
    while i+window<len(base):
        if base.daily.iat[i]<=-drop+1e-12:
            ret=base.nav.iat[i+window]/base.nav.iat[i]-1
            spans.append((i,i+window,ret>=bounce-1e-12))
            i+=window+1
        else:
            i+=1
    return spans


def run(prepared,fee=.0015,target=.03,focus=COMBO):
    if not (0<=fee<.02 and 0<target<=.2 and focus in MODES):
        raise ValueError('비용·목표 확인 필요')
    days,w,arr=prepared
    gap,close,targets,info=signals(days,w,arr,target)
    def sim(t):
        return trade(gap,close,w.sum(),t,fee).set_axis(days[WARM:])
    series={HOLD:sim(None),FIX:sim(np.full(len(gap),min(w.sum(),.7)))}
    series.update({k:sim(v) for k,v in targets.items()})
    # This control is ex post only, never used by a signal.
    series[MATCH]=sim(np.full(len(gap),1-series[focus].cash.mean()))
    base=series[HOLD]
    spans=events(base)
    drops=base.daily<=-.03+1e-12
    rows=[]
    comparisons=[]
    for key,x in series.items():
        ret=x.daily
        x['dd']=x.nav/x.nav.cummax().clip(lower=1)-1
        outcomes=[]
        for i,j,hit in spans:
            base_ret=base.nav.iat[j]/base.nav.iat[i]-1
            ret5=x.nav.iat[j]/x.nav.iat[i]-1
            partial=bool(hit and ret5<.8*base_ret-1e-12)
            missed=bool(hit and ret5<=0)
            if hit:
                outcomes.append((base_ret,ret5,partial,missed))
            comparisons.append(dict(rule=key,day=x.index[i].strftime('%Y-%m-%d'),end=x.index[j].strftime('%Y-%m-%d'),
                drop=base.daily.iat[i],strategy_drop=ret.iat[i],bounce=hit,ref=base_ret,actual=ret5,
                shortfall=base_ret-ret5,partial=partial,missed=missed))
        rows.append(dict(rule=key,total=x.nav.iat[-1]-1,mdd=x.dd.min(),vol=ret.std()*np.sqrt(252),
            avg=x.cash.mean(),worst=ret.min(),worst_gap=x.gap.min(),turn=x.turn.sum(),
            big=int((ret<=-.03+1e-12).sum()),protected=int((ret[drops]>base.daily[drops]+1e-10).sum()),
            under=sum(z[2] for z in outcomes),miss=sum(z[3] for z in outcomes),
            capture=sum(z[1] for z in outcomes)/sum(z[0] for z in outcomes) if outcomes else np.nan))
    return pd.DataFrame(rows).set_index('rule'),series,pd.DataFrame(comparisons),info
