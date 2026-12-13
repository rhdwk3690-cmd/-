"""Non-overlapping analyst baskets. Only derived aggregates leave the stock cache."""
import json
from pathlib import Path
if __package__:
    from .sector_data import ROOT,save
else:
    from sector_data import ROOT,save

BASKETS={
    '반도체': '005930 000660 000990 042700 240810 036930 403870 058470 039030 089030 067310 095340',
    '전력기기·전선': '267260 298040 010120 062040 103590 001440 000500',
    '조선': '329180 042660 010140 009540',
    '바이오·제약': '207940 068270 196170 298380 347850 128940 310210 226950',
    '기판·전자부품': '009150 353200 222800 007660 007810 356860 011070',
    '이차전지': '373220 006400 247540 086520 003670 066970 078600',
    '자동차·부품': '005380 000270 012330 204320 005850',
    '로봇': '277810 454910 108490 348340 090710 389500',
    '방산·항공우주': '012450 047810 079550 272210 064350',
    '은행': '105560 055550 086790 316140 024110 175330 138930',
    '증권': '006800 005940 016360 039490 071050',
    '건설': '000720 006360 047040 028050',
    '인터넷·IT서비스': '035420 035720 018260 064400 307950',
    '정보보안': '053800 263860 356680 203650 054920',
    '화장품': '278470 483650 192820'
}
BASKETS={label:codes.split() for label,codes in BASKETS.items()}
CODES=[c for codes in BASKETS.values() for c in codes]
if len(set(CODES))!=len(CODES):
    raise ValueError('duplicate basket name or ticker')


def aggregate(days,folder,reference):
    history={}
    detail={}
    raw={}
    for day in days:
        all_values={}
        for m in ('KOSPI','KOSDAQ'):
            rows=json.loads((folder/m/(day+'.json')).read_text())
            if len(rows)<350 or set(all_values).intersection(rows):
                raise ValueError('Bad stock universe')
            vals={c:r[5] for c,r in rows.items()}
            if any(type(v)!=int or v<=0 for v in vals.values()):
                raise ValueError('Invalid turnover')
            if day in reference and sum(vals.values())!=reference[day][m][4]:
                raise ValueError('Dashboard turnover mismatch '+day+' '+m)
            all_values.update(vals)
        raw[day]={c:all_values.get(c) for c in CODES}
        row={'시장':sum(all_values.values())}
        for label,codes in BASKETS.items():
            row[label]=sum(raw[day][c] for c in codes) if all(raw[day][c] for c in codes) else None
        history[day]=row
    for n in (1,5,10):
        def avg(group,c):
            vals=[raw[d][c] for d in group]
            return round(sum(vals)/n) if all(vals) else None
        detail[str(n)]={c:[avg(days[-2*n:-n],c),avg(days[-n:],c)] for c in CODES}
    return history,detail


def main():
    data=lambda key:json.loads((ROOT/(key+'.json')).read_text())
    idx=data('krx_indices')
    rank=data('kr_flow')
    ref=data('pulse_breadth')
    days=sorted(idx)[-30:]
    if len(days)!=30 or days[-1]!=rank['date'] or rank['status']!='verified':
        raise ValueError('unaligned market data')
    if len(set(days)&set(ref))<20:
        raise ValueError('insufficient baseline dates')
    history,detail=aggregate(days,Path('bt-cache'),ref)
    names={x['ticker']:x['name'] for x in rank['top200']}
    path=ROOT/'kr_themes.json'
    prev=json.loads(path.read_text()) if path.exists() else {}
    if prev.get('date','')>days[-1]:
        raise ValueError('date regression')
    names={c:names.get(c) or prev.get('names',{}).get(c) or c for c in CODES}
    bad=[label for label in BASKETS if any(r[label] is None for r in history.values())]
    print('Korean baskets',days[-1],len(CODES),'tickers. Withheld series',bad)
    if len(bad)>len(BASKETS)//3:
        raise ValueError('insufficient stock data')
    save(path,dict(source='KRX Open API',date=days[-1],names=names,history=history,detail=detail))


if __name__=='__main__':
    main()
