"""Evaluation of closing signals. No trading rule, fitting or automatic activation."""
import csv
import json
import sys
from pathlib import Path
from statistics import mean

MARKETS = ('KOSPI','KOSDAQ')
RULES = ['rising','adr_down','narrow','crowding','weak','two','rising_two','all_three','live_crowding','live_watch']
ROOT = Path(__file__).resolve().parents[1]
IDX = json.loads((ROOT/'data/krx_indices.json').read_text())
DAYS = sorted(IDX)[-220:]


def read(path):
    features, gaps = {}, {}
    for line in Path(path).read_text().splitlines():
        parts = line.split()
        if not parts or parts[0] not in ('INTERNAL','GAP'):
            continue
        kind,m,d,*fields = parts
        data = features if kind == 'INTERNAL' else gaps
        assert (m,d) not in data and m in MARKETS and d in DAYS
        data[m,d] = list(map(float,fields))
    assert len(features) == len(MARKETS)*len(DAYS)
    return features,gaps


def observe(m, features):
    prices = [IDX[d][m][0] for d in DAYS]
    volume = [IDX[d][m][2] for d in DAYS]
    data = [features[m,d] for d in DAYS]
    def adr(t):
        w = data[t-19:t+1]
        return 100*sum(x[0] for x in w)/sum(x[1] for x in w)
    rows = []
    for t in range(25, len(DAYS)):
        adr_now = adr(t)
        delta = adr_now - adr(t-5)
        share = data[t][3]-data[t-5][3]
        wins, n = data[t][4:]
        assert 16<=n<=20 and 0<=wins<=n
        rising = prices[t]>prices[t-5]
        weak = wins*2<n
        crowd = share>=2
        fall = delta<0
        count = int(weak)+int(crowd)+int(fall)
        dd = sum(prices[i]<=.998*prices[i-1] and volume[i]>volume[i-1]
                 and max(prices[i:t+1])<1.05*prices[i] for i in range(t-24,t+1))
        moving = mean(prices[t-19:t+1])
        trend = prices[t]<moving and moving<mean(prices[t-24:t-4])
        live = rising and fall and crowd
        watch = live or sum([trend,dd>=4,adr_now<90 and fall])>=2
        rows.append(dict(market=m,day=DAYS[t],t=t,rising=rising,adr_down=fall,narrow=rising and fall,
                         crowding=crowd,weak=weak,two=count>=2,rising_two=rising and count>=2,
                         all_three=count==3,live_crowding=live,live_watch=watch,
                         pct5=100*(prices[t]/prices[t-5]-1),delta=delta,share=share,
                         wins=int(wins),n=int(n),dd=dd))
    return rows


def label(m, rows, gaps, h=3):
    prices = [IDX[d][m][0] for d in DAYS]
    crashes = {j for j in range(1,len(DAYS)) if prices[j]<=.97*prices[j-1]}
    result=[]
    for r in rows:
        t=r['t']
        if t+h>=len(DAYS):
            continue
        hits = sorted(j for j in range(t+1,t+1+h) if j in crashes)
        first = hits[0] if hits else None
        gap = bool(gaps[m,DAYS[first]][1]) if hits and (m,DAYS[first]) in gaps else None
        result.append(dict(r,hit=bool(hits),gap=gap,quiet=not bool(crashes.intersection(range(t-4,t+1))),
                           first=DAYS[first] if hits else '',end=DAYS[t+h]))
    return result


def rate(rows):
    if not rows:
        return '—'
    hits = sum(r['hit'] for r in rows)
    return f'{hits}/{len(rows)} ({100*hits/len(rows):.1f}%)'


def summarize(rows, rule):
    on = [r for r in rows if r[rule]]
    off = [r for r in rows if not r[rule]]
    diff = (100*(mean(r['hit'] for r in on)-mean(r['hit'] for r in off))) if on and off else float('nan')
    return [rule,rate(on),rate(off),f'{diff:+.1f}' if on and off else '']


def timeline(path, features, gaps):
    with open(path, 'w', encoding='utf-8-sig', newline='') as fp:
        w=csv.writer(fp,lineterminator='\n')
        w.writerow(['시장','종가 기준일','5일 지수 상승','ADR20 하락','상위10 거래대금 비중 2%p 이상 확대',
                    '기존 주도주 과반 미만이 지수 상회','유효 DD','복합 위험 조건','연속 충족일수(표본 내)',
                    '최근 5거래일 급락 없음','향후 3일 중 첫 급락일','해당일 개장 -3% 이하'])
        for m in MARKETS:
            streak=0
            for r in label(m,observe(m,features),gaps,3):
                streak = streak+1 if r['live_watch'] else 0
                w.writerow([m,r['day'],int(r['rising']),int(r['adr_down']),int(r['crowding']),int(r['weak']),
                            r['dd'],int(r['live_watch']),streak,int(r['quiet']),r['first'] or '없음',
                            ('미확인' if r['hit'] else '') if r['gap'] is None else int(r['gap'])])


def main(path):
    features,gaps=read(path)
    if len(sys.argv)>2:
        timeline(sys.argv[2],features,gaps)
    writer=csv.writer(sys.stdout,lineterminator='\n')
    writer.writerow(['market','horizon','period','rule','signal_hit','no_signal_hit','difference_pp'])
    for m in MARKETS:
        rows=observe(m,features)
        for h in (1,3,5):
            labeled=label(m,rows,gaps,h)
            groups={'all':labeled,
                    'through_aug':[r for r in labeled if r['end']<'2026-09-01'],
                    'from_sep':[r for r in labeled if r['day']>='2026-09-01'],
                    'no_recent_crash':[r for r in labeled if r['quiet']],
                    'up_5d':[r for r in labeled if r['rising']]}
            for period, subset in groups.items():
                for rule in RULES:
                    writer.writerow([m,h,period]+summarize(subset,rule))
            for offset in range(h):
                writer.writerow([m,h,f'nonoverlap_{offset}']+summarize(labeled[offset::h],'live_watch'))
            for prev,cur,key in ((0,0,'off'),(0,1,'onset'),(1,1,'ongoing'),(1,0,'ended'),(1,1,'second_day_only')):
                block = [r for i,r in enumerate(labeled) if i and labeled[i-1]['live_watch']==prev
                         and r['live_watch']==cur and (key!='second_day_only' or (i>=2 and not labeled[i-2]['live_watch']))]
                writer.writerow([m,h,'transition',key,rate(block),'',''])
                writer.writerow([m,h,'transition_quiet',key,rate([r for r in block if r['quiet']]),'',''])
            if h==1:
                event_rows=[]
                for i,r in enumerate(labeled):
                    if i<2:
                        continue
                    prior=[n+1 for n in range(3) if labeled[i-n]['live_watch']]
                    event_rows.append(dict(r,prior=prior,flag=bool(prior)))
                for key,include in [('any', lambda r:True),('quiet',lambda r:r['quiet']),
                                    ('gap',lambda r:r['gap'] is True),('other_open',lambda r:r['gap'] is False),
                                    ('unknown',lambda r:r['gap'] is None)]:
                    group = [r for r in event_rows if r['hit'] and include(r)]
                    for lead in (1,2,3):
                        found = [dict(r,hit=any(n<=lead for n in r['prior'])) for r in group]
                        writer.writerow([m,lead,'before_event',key,rate(found),'',''])
                writer.writerow([m,1,'quiet_3_prior_days']+summarize([r for r in event_rows if r['quiet']],'flag'))


if __name__ == '__main__':
    main(sys.argv[1])
