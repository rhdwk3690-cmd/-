"""Compare KRX leadership and subsequent market outcomes using the same historical cross sections."""
import csv
import sys
from statistics import median
from check_internals import DAYS, IDX, MARKETS, label, observe, read
from leader_rotation import THRESHOLD

def compare(path, baseline):
    observed={}
    for line in open(path):
        if not line.startswith('ROT '):
            continue
        _,market,day,*values=line.split()
        wins,n,added,qualified=map(int,values[:4])
        assert (market,day) not in observed and 0<=qualified<=added<=20
        observed[market,day]=wins,n,added,qualified,*map(float,values[4:])
    assert len(observed)==390
    features,gaps=read(baseline)
    for m in MARKETS:
        rows=observe(m,features)
        for r in rows:
            wins,n,r['added'],r['qualified'],r['old_pp'],r['new_pp'],r['covered']=observed[m,r['day']]
            assert (wins,n)==(r['wins'],r['n'])
        for horizon in (1,3,5):
            series=label(m,rows,gaps,horizon)
            for r in series:
                r['forward']=100*(IDX[r['end']][m][0]/IDX[r['day']][m][0]-1)
            weak=[r for r in series if r['weak']]
            samples={'all_weak':weak,'through_aug':[r for r in weak if r['end']<'2026-09-01'],
                     'from_sep':[r for r in weak if r['day']>='2026-09-01'],
                     'index_up':[r for r in weak if r['rising']],
                     'index_not_up':[r for r in weak if not r['rising']],
                     'no_recent_crash':[r for r in weak if r['quiet']],
                     'first_weak':[r for i,r in enumerate(series) if i and r['weak'] and not series[i-1]['weak']]}
            for k in range(horizon):
                samples['spaced_'+str(k)]=[r for r in series[k::horizon] if r['weak']]
            for name,sample in samples.items():
                for cutoff in (THRESHOLD,8,10,'share'):
                    pool=sample if cutoff!='share' else [r for r in sample if r['old_pp']<0 and r['covered']==20]
                    for group in ('more','fewer'):
                        s=[r for r in pool if ((r['new_pp']>=-r['old_pp']) if cutoff=='share' else r['qualified']>=cutoff)==(group=='more')]
                        hits=sum(r['hit'] for r in s)
                        yield [m,horizon,name,cutoff,group,len(s),hits,
                               round(100*hits/len(s),1) if s else '',
                               round(median(r['forward'] for r in s),2) if s else '']


if __name__=='__main__':
    writer=csv.writer(sys.stdout,lineterminator='\n')
    writer.writerow(['시장','이후 거래일','표본','후보 기준','구분','기준일 수','급락 포함','급락 비율(%)','누적 지수수익률 중앙값(%)'])
    writer.writerows(compare(*sys.argv[1:]))
