"""Daily portfolio accounting. Close decisions enter at the following open."""
from statistics import mean

CAPITAL = 100_000_000
SLOTS = 10
FEE = 0.0015


def performance(curve):
    peak = curve[0]
    dd = []
    for nav in curve:
        peak=max(peak,nav)
        dd.append(100*(nav/peak-1))
    return dict(ret=round(100*(curve[-1]/curve[0]-1),3), mdd=round(min(dd),3),
                nav=[round(x) for x in curve], dd=[round(x,3) for x in dd])


def simulate(days, quotes, signals, indicators, names, *, earnings=True, stop=True,
             cooldown=0, cap=None, fee=FEE):
    cash=CAPITAL
    curve=[cash]
    trades=[]
    positions={}
    last_stop={}
    exposure=[]
    gaps=adjustments=skipped=0

    def sell(code, price, reason):
        nonlocal cash
        p=positions.pop(code)
        proceeds=price*p['qty']*(1-fee)
        cash+=proceeds
        stopped=reason in ('ATR','갭 손절')
        if stopped:
            last_stop[code]=i
        else:
            last_stop.pop(code,None)
        trades.append(dict(code=code,name=names.get(code,code),signal=days[p['i']-1],
                           entry=days[p['i']],exit=days[i],days=i-p['i']+1,
                           buy=p['open'],sell=round(price,2),reason=reason,
                           pnl=round(proceeds-p['cost']),ret=round(100*(proceeds/p['cost']-1),3),
                           reentry=p['again'],repeat=p['again'] and stopped,
                           filing=p['filing'],period=p['period'],adjusted=p['adjusted']))

    for i in range(1,len(days)):
        today=quotes[i]
        existing=set(positions)
        for c in sorted(existing):
            p=positions[c]
            if c not in today:
                gaps+=1
                continue
            _,_,close,delta,op,_,_=today[c]
            base=close-delta
            if base!=p['last']:
                ratio=base/p['last']
                p['qty']/=ratio
                p['floor']*=ratio
                p['adjusted']=True
                adjustments+=1
            p['last']=close
            if p['exit']:
                sell(c,op,'추세 이탈')
            elif stop and op<=p['floor']:
                sell(c,op,'갭 손절')

        # Size from prior NAV. An intraday stop cannot free an opening slot.
        for s in signals[i-1]:
            if len(positions)>=SLOTS: break
            c=s['code']
            if c in existing or (earnings and not s['pass']): continue
            if cap and s['atr_pct']>cap: continue
            since=i-last_stop.get(c,-100)
            if since<=cooldown: continue
            if c not in today: continue
            h,l,close,delta,op,_,_=today[c]
            # Ignore new orders on an ex-date or a locked limit-up open.
            if close-delta!=s['close'] or op>=s['close']*1.295:
                skipped+=1
                continue
            qty=int(min(cash,curve[-1]/SLOTS)/(op*(1+fee)))
            if qty<=0: continue
            cost=qty*op*(1+fee)
            cash-=cost
            positions[c]=dict(qty=qty,cost=cost,open=op,i=i,last=close,exit=False,
                              floor=op-2*s['atr'],again=since<=10,adjusted=False,
                              filing=s['filing'] if earnings else '',period=s['period'] if earnings else '')
        for c in list(positions):
            if c not in today: continue
            p=positions[c]
            if stop and today[c][1]<=p['floor']:
                sell(c,p['floor'],'ATR')
                continue
            t=indicators(i,c)
            if 'issue' not in t:
                p['exit']=t['plus']<=t['minus'] or t['rs60']<=0
        value=sum(p['qty']*p['last'] for p in positions.values())
        exposure.append(100*value/(cash+value))
        if i==len(days)-1:
            for c in list(positions):
                if c not in today: raise ValueError('Cannot close suspended stock')
                sell(c,positions[c]['last'],'기간 종료')
            value=0
        assert cash>=-0.001 and len(positions)<=SLOTS
        curve.append(cash+value)
    assert abs(sum(t['pnl'] for t in trades)-(cash-CAPITAL))<=len(trades)*.51
    return dict(**performance(curve),trades=trades,count=len(trades),
                stops=sum(t['reason'] in ('ATR','갭 손절') for t in trades),
                losses=sum(t['pnl']<0 for t in trades),
                win=round(100*sum(t['pnl']>0 for t in trades)/len(trades),1) if trades else None,
                reentries=sum(t['reentry'] for t in trades),repeats=sum(t['repeat'] for t in trades),
                exposure=round(mean(exposure),1),gaps=gaps,adjustments=adjustments,skipped=skipped)
