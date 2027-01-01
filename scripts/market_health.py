"""Audit dashboard snapshots without emitting prices or accessing remote feeds."""
from datetime import date,datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import json,os
from report_period import eligible

if __package__:
    from . import kr_sessions as sessions_kr
else:
    import kr_sessions as sessions_kr

def main():
    root=Path(__file__).resolve().parents[1]/'data'
    today=datetime.now(ZoneInfo('Asia/Seoul')).date()
    def get(k):
        try:return json.loads((root/(k+'.json')).read_text())
        except (OSError,ValueError):return {}
    rank=get('kr_flow')
    day=rank.get('date')
    codes={r['ticker'] for r in rank.get('top200',[])}
    problems=[]
    lines=['## Market health · '+str(today)+' KST','','|Source|Date|Coverage|Status|','|---|---|---|---|']
    def check(label,d,coverage,ok,limit=4,align=True):
        try:age=sessions_kr.age(today,date.fromisoformat(d))
        except (TypeError,ValueError):age=-1
        good=ok and 0<=age<=limit and (not align or day==d)
        lines.append(f'|{label}|{d}|{coverage}|{"PASS" if good else "CHECK"}|')
        if not good:problems.append(label)
    check('KRX TOP200',day,len(codes),rank.get('status')=='verified' and len(codes)==len(rank.get('top200',[]))==200)
    mix=rank.get('unified') or {}
    check('NXT combined',mix.get('source_nxt_day'),len(mix.get('top200',[])),mix.get('status')=='verified_partial_nxt_sessions' and len(mix.get('top200',[]))==200)
    for k,minimum in [('pulse_breadth',25),('krx_indices',205),('pulse_etf',2)]:
        obj=get(k)
        d=max(obj,default=None)
        check(k,d,len(obj),len(obj)>=minimum and (len(obj[d])>=300 if k=='pulse_etf' else set(obj[d])=={'KOSPI','KOSDAQ'}))
    tech=get('kr_top_technicals')
    rows=tech.get('rows',{})
    n=sum('issue' not in v for v in rows.values())
    check('Technicals',tech.get('date'),f'{n}/200',set(rows)==codes and n>=100 and tech.get('days')==sorted(get('krx_indices'))[-90:])
    dart=get('kr_dart_quarters')
    period,valid=eligible(dart.get('rows',{}),codes,day) if day else ('',{})
    n=sum(v.get('status')=='ok' for v in valid.values())
    check('DART '+str(period),dart.get('universe_asof'),f'{n} complete, {len(valid)-n} partial, {len(codes)-len(valid)} missing',bool(n) and dart.get('source')=='OpenDART official periodic financial statements')
    cash=get('kr_kofia_liquidity')
    h=cash.get('history') or []
    check('FreeSIS',cash.get('latest_date'),len(h),len(h)>=60 and h[-1]['date']==cash.get('latest_date') and cash.get('status')=='official_source_validated',5,False)
    text='\n'.join(lines)+'\n'
    print(text)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:f.write(text)
    for label in problems:print('::warning::Review '+label)
    if problems:raise SystemExit(1)
if __name__=='__main__':main()
