"""KRX and OpenDART 2026 pilot. All dates are Korean session dates."""
from datetime import datetime
from functools import lru_cache
import json
from bt_engine import simulate, performance, CAPITAL
from bt_facts import DATA, FACTS, MARKETS, read_day, top
from collect_dart_quarters import choose_account, SALES_NAMES, OP_NAMES, growth
from krx_technicals import metrics

CASES={
    '기본':{},
    '손절 후 5일 대기':dict(cooldown=5),
    'ATR 손절 제외':dict(stop=False),
    'ATR 5% 이하':dict(cap=5),
    '실적 조건 제외':dict(earnings=False),
    '비용 2배':dict(fee=.003),
}


def main():
    idx=json.loads((DATA/'krx_indices.json').read_text())
    history=json.loads(FACTS.read_text()) if FACTS.exists() else dict(dates=sorted(idx)[-220:],records={})
    dates=history['dates']
    assert len(dates)==220 and dates==sorted(idx)[-220:] and dates[89]>='2026-05-20' and dates[-1]<'2027-01-01'
    days=dates[89:]
    rows=[read_day(day) for day in dates]
    bars=rows[89:]
    latest=json.loads((DATA/'kr_flow.json').read_text())
    if latest['date']==dates[-1]:
        expected=[r['ticker'] for r in latest['top200']]
        print('Latest TOP200 match',len(set(expected)&set(top(bars[-1]))))
        assert top(bars[-1])==expected
    facts={c:statements(reports) for c,reports in history['records'].items()}
    print('Example',facts.get('005930'),flush=True)

    @lru_cache(None)
    def indicators(i,c):
        m=bars[i][c][6]
        prices=[r[c][:4] if c in r and r[c][6]==m else None for r in rows[i:i+90]]
        return metrics(prices,[idx[d][m][0] for d in dates[i:i+90]])

    signals=[]
    audit=[]
    union=set()
    for i,day in enumerate(days):
        ready=technical=0
        picks=[]
        for c in top(bars[i]):
            union.add(c)
            f=available(facts.get(c,{}),day)
            t=indicators(i,c)
            if 'issue' in t: continue
            technical+=1
            if t['rs60']>0 and t['plus']>t['minus'] and t['adx']>=20:
                ready+=int(bool(f))
                picks.append(dict(code=c,close=bars[i][c][2],**t,**(f or {'pass':False,'period':'','filing':''})))
        signals.append(sorted(picks,key=lambda t:(-t['rs60'],t['code'])))
        audit.append([day,technical,len(picks),ready,sum(x['pass'] for x in picks)])
    # Cross-check independently saved daily indicators and full-statement screen.
    live=json.loads((DATA/'kr_top_technicals.json').read_text())
    if live['date']==dates[-1]:
        for c,t in live['rows'].items():
            observed=indicators(len(days)-1,c)
            if 'issue' in t:
                assert observed.get('issue')==t['issue']
            else:
                assert all(abs(observed[k]-t[k])<1e-6 for k in ('adx','plus','minus','rs60','atr'))
        print('Verified 200 current technical records')
    if not FACTS.exists():
        print('Coverage preview',len(union),audit[0],audit[-1])
        r=simulate(days,bars,signals,indicators,{},earnings=False)
        print('KOSPI + KOSDAQ trend control',{k:v for k,v in r.items() if type(v)!=list})
        print('No report cache. Only quotes audited. No portfolio file written.')
        return
    reported=json.loads((DATA/'kr_dart_quarters.json').read_text())['rows']
    usable=equal=0
    for c in top(bars[-1]):
        f=available(facts.get(c,{}),days[-1])
        expected=reported.get(c,{})
        if not f or f['period']!=expected.get('period') or expected.get('status')!='ok': continue
        usable+=1
        equal+=int(f['pass']==all((expected.get(field) or 0)>0 for field in
                              ('revenue_yoy_pct','revenue_qoq_pct','op_yoy_pct','op_qoq_pct')))
    print('Full statement growth gate match',equal,'of',usable)
    assert usable>=80 and equal/usable>=.95
    print('Coverage',len(union),audit[0],audit[-1],flush=True)
    assert min(r[1] for r in audit)>90
    assert sum(r[3] for r in audit)>0.65*sum(r[2] for r in audit)
    for month in sorted({a[0][:7] for a in audit}):
        part=[a for a in audit if a[0].startswith(month)]
        print('Coverage',month,sum(a[3] for a in part),sum(a[2] for a in part),sum(a[4] for a in part))
    portfolios={}
    for title,params in CASES.items():
        r=simulate(days,bars,signals,indicators,history['names'],**params)
        print(title,{k:v for k,v in r.items() if type(v)!=list},flush=True)
        assert r['count']>0
        if params.get('earnings',True):
            assert all(t['filing'] and t['filing']<t['signal']<t['entry']<=t['exit'] for t in r['trades'])
        portfolios[title]=r
    benchmarks={m:performance([CAPITAL*idx[d][m][0]/idx[days[0]][m][0] for d in days]) for m in MARKETS}
    for m,r in benchmarks.items():
        print(m,r['ret'],r['mdd'])
    output=dict(checked=usable,matched=equal,days=days,universe=len(union),audit=audit,portfolios=portfolios,benchmarks=benchmarks)
    (DATA/'strategy_bt.json').write_text(json.dumps(output,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')


def statements(reports):
    """Use receipt dates for every input. A newer incomplete filing invalidates the older one."""
    result={}
    for q in (1,2,3):
        period=f'2026Q{q}'
        if not reports.get(period): continue
        def filing(k):
            return max(datetime.strptime(x['rcept_no'][:8],'%Y%m%d').date().isoformat()
                       for x in reports[k])
        record={'filed':filing(period)}
        result[q]=record
        keys=[period]+([f'2026Q{q-1}'] if q>1 else ['2025Q4','2025Q3'])
        if not all(reports.get(k) for k in keys): continue
        fs='CFS' if any(x['fs_div']=='CFS' for x in reports[period]) else 'OFS'
        def pair(k,field='thstrm_amount'):
            rows=[r for r in reports[k] if r['fs_div']==fs]
            return tuple(choose_account(rows,set(),names,field) for names in (SALES_NAMES,OP_NAMES))
        current,prior,prev=pair(period),pair(period,'frmtrm_amount'),pair(keys[1])
        if None in current+prior+prev: continue
        if q==1:
            nine=pair('2025Q3','thstrm_add_amount')
            if None in nine: continue
            prev=tuple(x-y for x,y in zip(prev,nine))
        if min(current[0],prior[0],prev[0])<=0: continue
        check=all((growth(x,y) or 0)>0 for old in (prior,prev) for x,y in zip(current,old))
        record.update({'pass':check,'filing':max(map(filing,keys)),'period':period})
    return result


def available(reports,day):
    # Fixed conservative cutoffs prevent stale Q1/Q2 data after reporting season.
    minimum=3 if day>='2026-11-17' else 2 if day>='2026-08-18' else 1
    for q in range(3,minimum-1,-1):
        item=reports.get(q)
        if item and item['filed']<day:
            return item if item.get('filing','9999')<day else None
    return None


if __name__=='__main__': main()
