"""Build anonymous market-wide scenarios from the existing KRX stock caches."""
import json
from pathlib import Path
from datetime import date, datetime
from zoneinfo import ZoneInfo
from sector_data import ROOT, save
from sector_themes import CODES

# Broad fixed universe. No account inputs are read or published by this job.
UNIVERSE = set(CODES) | {'005935', '000150'}
MARKETS = ('KOSPI','KOSDAQ')


def change(prev, bar):
    """Integer ppm, referenced to the same prior close for opening and closing."""
    if not prev or not bar or bar[2]-bar[3] != prev[2]:
        return None
    if not (bar[0] >= max(bar[4],bar[2]) >= min(bar[4],bar[2]) >= bar[1] > 0 and prev[2]>0):
        return None
    return [round(1_000_000*(bar[i]/prev[2]-1)) for i in (4,2)]


def build():
    read=lambda f:json.loads(f.read_text())
    idx=read(ROOT/'krx_indices.json')
    rank=read(ROOT/'kr_flow.json')
    days=sorted(idx)[-220:]
    anchor=days[-1]
    if (rank['status']!='verified' or rank['date']!=anchor or len(days)<45
            or not 0<=(datetime.now(ZoneInfo('Asia/Seoul')).date()-date.fromisoformat(anchor)).days<=5):
        raise ValueError('Awaiting aligned KRX sessions')
    stocks={x['ticker']:x for x in rank['top200']}
    if len(stocks)!=200:
        raise ValueError('Invalid rank')
    selected=sorted(UNIVERSE | set(stocks))
    path=ROOT/'kr_defense.json'
    old=read(path) if path.exists() else {}
    if old.get('date','')>anchor:
        raise ValueError('Date regression')
    study_path=ROOT/'kr_volstudy.json'
    prior=read(study_path) if study_path.exists() else {}
    offsets={d:i for i,d in enumerate(prior.get('days',[]))}
    study={c:[] for c in selected}
    folders=[Path('bt-cache'),Path('archive/bt-cache')]
    def find(m,d):
        return next((p/m/(d+'.json') for p in folders if (p/m/(d+'.json')).is_file()),None)
    by_day={}
    prev={}
    for day in days:
        quotes={}
        for market in MARKETS:
            f=find(market,day)
            if f is None:
                if day in days[-45:]:
                    raise ValueError('Missing rotation cache '+day+' '+market)
                continue
            table=read(f)
            if len(table)<350:
                raise ValueError('Short KRX file')
            for code in selected:
                if code in table:
                    if code in quotes:
                        raise ValueError('Duplicate security')
                    quotes[code]=(market,table[code])
        if day==anchor:
            for code,row in stocks.items():
                if code not in quotes or row['market']!=quotes[code][0] or row['close']!=quotes[code][1][2]:
                    raise ValueError('Rank mismatch '+code)
        if day!=days[0]:
            rates={}
            for code in selected:
                if code in prev and code in quotes and prev[code][0]==quotes[code][0]:
                    p=prev[code][1][2]
                    bar=quotes[code][1]
                    rates[code]=change(prev[code][1],bar)
                    tr=round(1_000_000*(max(bar[0],p)-min(bar[1],p))/p)
                    point=rates[code]+[tr] if rates[code] else None
                elif day not in days[-44:] and day in offsets and code in prior.get('rows',{}):
                    point=prior['rows'][code][offsets[day]]
                    rates[code]=point[:2] if point else None
                elif day not in days[-44:] and old.get('markets',{}).get(code):
                    rates[code]=old['history'].get(day,{}).get(code)
                    point=None
                else:
                    point=None
                study[code].append(point)
            by_day[day]={k:v for k,v in rates.items() if v is not None}
        prev=quotes
    usable={}
    for day in reversed(days[1:][-120:]):
        if len(by_day[day])<100:
            break
        usable[day]=by_day[day]
    if len(usable)<44:
        raise ValueError('Insufficient verified KRX returns')
    markets={c:v[0] for c,v in prev.items()}
    history={d:usable[d] for d in sorted(usable)}
    save(path,dict(source='KRX Open API',date=anchor,unit='ppm',markets=markets,history=history))
    save(study_path,dict(source='KRX Open API',date=anchor,unit='ppm',markets=markets,
                         days=days[1:],rows=study))
    print('Study',len(days)-1,'days',sum(all(v) for v in study.values()),'complete',study_path.stat().st_size,'bytes')
    print('KRX defense',anchor,len(history),'days,',len(markets),'tickers,',
          len(set.intersection(*map(set,history.values()))),'continuous',path.stat().st_size,'bytes')


if __name__=='__main__':
    build()
