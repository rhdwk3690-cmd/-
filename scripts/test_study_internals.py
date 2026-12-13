"""Cross-check market conditions and the timing of signals. Run with combined study log."""
import json
import sys
from datetime import date
from check_internals import read, observe, label, MARKETS, DAYS, IDX, ROOT
from study_internals import features, trailing
from market_watch import evaluate


def test(path):
    lookup, gaps=read(path)
    reference=json.loads((ROOT/'data/pulse_breadth.json').read_text())
    for m in MARKETS:
        rows=observe(m,lookup)
        assert len(rows)==195 and len(label(m,rows,gaps))==192
        # For each date, truncate all stock aggregates and recompute the last feature.
        for i in (25,80,125,217):
            old = {k:v for k,v in lookup.items() if k[1]<=DAYS[i]}
            assert all(k[1]<=DAYS[i] for k in old)
            # Poison future aggregates: no future breadth or turnover may leak in.
            mutated={k:old.get(k,[0]*6) for k in lookup}
            from check_internals import DAYS as calendar
            future=calendar[i+1:]
            try:
                del calendar[i+1:]
                assert observe(m,mutated)[-1]==rows[i-25]
            finally:
                calendar.extend(future)
        for day in reference:
            a=reference[day][m]
            row=lookup[m,day]
            assert row[:3]==a[:3] and abs(row[3]-100*a[3]/a[4])<.00001
        for i in range(24,len(reference)):
            d=sorted(reference)[i]
            r=next(x for x in rows if x['day']==d)
            res=evaluate(m,{k:v for k,v in IDX.items() if k<=d},
                         {k:v for k,v in reference.items() if k<=d},
                         dict(dd_count=r['dd'],status='verified',date=d),d,date.fromisoformat(d))
            assert r['live_watch']==(len(res['hits'])>=2 or '상승 쏠림' in res['hits'])
        for h in (1,3,5):
            for x in label(m,rows,gaps,h):
                t=x['t']
                assert x['end']==DAYS[t+h]
                actual=[DAYS[i] for i in range(t+1,t+h+1) if IDX[DAYS[i]][m][0]<=.97*IDX[DAYS[i-1]][m][0]]
                assert x['first']==(actual[0] if actual else '')
        print('PASS',m,len(rows),'inputs',len(reference),'overlap',len(reference)-24,'live rule checks')
    # Simulate an unadjusted stock split and a missing quote.
    x=[{'A':[100,100,100,0,100,1000]},{'A':[50,50,50,0,50,500]},{}]
    assert trailing(x,'A',1,1) is None and trailing(x,'A',2,1) is None
    mock=[{str(c):[1,1,100+i,1,100+i,c+1] for c in range(400)} for i in range(29)]
    assert features(mock,[100]*29,25)==features(mock[:26],[100]*26,25)
    print('PASS price discontinuities and historical constituents')


if __name__=='__main__':
    test(sys.argv[1])
