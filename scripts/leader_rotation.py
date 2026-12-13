"""End-of-day KRX observations only. No trades, factor fitting, or forward labels."""
from pathlib import Path
import json
from datetime import date

ROOT = Path(__file__).resolve().parents[1] / 'data'
MARKETS = ('KOSPI', 'KOSDAQ')
THRESHOLD = 5


def performance(bars, code, end, days):
    if end < days or code not in bars[end-days]:
        return None
    initial = previous = bars[end-days][code][2]
    for i in range(end-days+1, end+1):
        q = bars[i].get(code)
        if not q or q[2]-q[3] != previous:
            return None
        previous = q[2]
    return previous / initial - 1


def leaders(bars, t):
    liquid = sorted(bars[t], key=lambda c: (-bars[t][c][5], c))[:100]
    ranked = [(r, c) for c in liquid if (r := performance(bars,c,t,20)) is not None]
    if len(ranked)<60:
        raise ValueError('20거래일 비교 자료 부족')
    return [c for _,c in sorted(ranked, reverse=True)[:20]]


def snapshot(bars, index, t):
    if t<25 or t>=len(bars) or t>=len(index):
        raise ValueError('26거래일 필요')
    prior = leaders(bars,t-5)
    current = leaders(bars,t)
    bench = index[t]/index[t-5]-1
    members = []
    for c in prior + [x for x in current if x not in prior]:
        ret = performance(bars,c,t,5)
        eligible = performance(bars,c,t,9) is not None
        change = None
        if eligible:
            recent = sum(bars[i][c][5] for i in range(t-4,t+1))
            before = sum(bars[i][c][5] for i in range(t-9,t-4))
            change = recent/before-1
        won = ret is not None and ret>bench
        candidate = c not in prior and won and ret>0 and change is not None and change>0
        def pct(x):
            return round(100*x,4) if x is not None else None
        members.append(dict(code=c,old=c in prior,now=c in current,beat=won,
                            candidate=candidate,r5=pct(ret),rs=pct(ret-bench if ret is not None else None),
                            turn=pct(change)))
    old = [x for x in members if x['old'] and x['r5'] is not None]
    if len(old)<16:
        raise ValueError('기존 주도주 비교 자료 부족')
    # Fixed baskets over the two adjacent five-session windows. A change of
    # share measures turnover concentration, not the transfer of investor funds.
    comparable = [x for x in members if x['turn'] is not None]
    totals = [sum(q[5] for i in range(a,a+5) for q in bars[i].values()) for a in (t-9,t-4)]
    def move(flag):
        group = [x['code'] for x in comparable if x[flag]]
        shares = [100*sum(bars[i][c][5] for c in group for i in range(a,a+5))/total
                  for a,total in zip((t-9,t-4),totals)]
        return round(shares[1]-shares[0],4)
    return dict(old_pp=move('old'),new_pp=move('candidate'),covered=sum(x['old'] for x in comparable),
                wins=sum(x['beat'] for x in old), valid=len(old),
                entered=len(members)-20, qualified=sum(x['candidate'] for x in members),
                index5=round(100*bench,4),members=members)


def calculate(market, days, idx, folder, research=False):
    bars = []
    for d in days:
        rows = json.loads((folder/(d+'.json')).read_text())
        if len(rows)<350 or any(len(c)!=6 or not c.isalnum() or len(v)!=6 or
             any(type(n)!=int for n in v) or min(v[2],v[5],v[2]-v[3])<=0 for c,v in rows.items()):
            raise ValueError('Invalid KRX stock history '+d)
        bars.append(rows)
    values = [idx[d][market][0] for d in days]
    hist = {}
    for i in range(25,len(days)):
        r=snapshot(bars,values,i)
        members=r.pop('members')
        hist[days[i]]=r
        if research:
            print('ROT',market,days[i],r['wins'],r['valid'],r['entered'],r['qualified'],r['old_pp'],r['new_pp'],r['covered'])
    return dict(history=dict(list(hist.items())[-20:]),members=members)


def build(research=False):
    idx=json.loads((ROOT/'krx_indices.json').read_text())
    rank=json.loads((ROOT/'kr_flow.json').read_text())
    n=220 if research else 45
    days=sorted(idx)[-n:]
    if len(days)!=n or rank['status']!='verified' or days[-1]!=rank['date'] or any(
            date.fromisoformat(d).weekday()>=5 or set(idx[d])!=set(MARKETS) for d in days):
        raise ValueError('지수와 거래대금 기준일 불일치')
    out=dict(date=days[-1],base=days[-6],version=1,source='KRX Open API')
    for m in MARKETS:
        folder=Path('bt-cache')/m
        last=json.loads((folder/(days[-1]+'.json')).read_text())
        for x in rank['top200']:
            if x['market']==m and last[x['ticker']][2]!=x['close']:
                raise ValueError('TOP200 종가 불일치')
        out[m]=calculate(m,days,idx,folder,research)
    return out


if __name__=='__main__':
    import sys
    research='--study' in sys.argv
    result=build(research)
    if research:
        for m in MARKETS:
            for day,entry in result[m]['history'].items():
                print('DAY',m,day,json.dumps(entry,separators=(',',':')))
            for item in result[m]['members']:
                print('MEMBER',m,json.dumps(item,separators=(',',':')))
    else:
        (ROOT/'kr_rotation.json').write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
