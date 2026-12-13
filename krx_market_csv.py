"""Verified arithmetic for user-supplied one-day KRX investor tables."""
import csv
import io
import re
from krx_csv_flow import amount

MARKETS=('코스피','코스닥','코스피200 선물')
ACTORS=('외국인','기관합계','개인')
UNITS={'원':1,'천원':1000,'백만원':1000000,'억원':100000000}


def clean(s):
    return re.sub(r'[\s_()·/\[\]-]', '', s)


def parse(raw, day, market, unit):
    if market not in MARKETS or unit not in UNITS or not 0<len(raw)<=5_000_000:
        raise ValueError('시장, 단위 또는 파일 크기를 확인하세요.')
    try:
        body=raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        try:
            body = raw.decode('cp949')
        except UnicodeDecodeError as exc:
            raise ValueError('UTF-8 또는 CP949 형식의 KRX CSV를 선택하세요.') from exc
    lines=csv.reader(io.StringIO(body,newline=''),strict=True)
    header=list(map(clean,next(lines,[])))
    def col(labels,required=True):
        hits=[i for i,v in enumerate(header) if v in labels]
        if len(hits)>1 or (not hits and required):
            raise ValueError(f'{labels[0]} 열을 확인하세요. 투자자별 거래실적의 기간 합계 표가 필요합니다.')
        return hits[0] if hits else None

    actor=col(['투자자구분','투자자','투자자유형','구분'])
    date_idx=col(['일자','거래일','기준일','날짜'],False)
    kinds=[('거래대금',unit,'net',UNITS[unit])]
    if market==MARKETS[2]:
        kinds.append(('거래량','계약','contracts',1))
    columns={}
    for kind,suffix,key,factor in kinds:
        ids=[]
        for name in ('매도','매수','순매수'):
            labels=[s for t in (kind+name,name+kind,kind+suffix+name) for s in (t,t+suffix)]
            ids.append(col(labels))
        columns[key]=(ids,factor)
    if any(h in header for h in ['종목코드','단축코드']):
        raise ValueError('종목별 순매수 표는 TOP 200 메뉴에서 불러오세요.')
    aliases={'기관':'기관합계','기관계':'기관합계','외국인투자자':'외국인'}
    result={}
    for n,row in enumerate(lines,2):
        if not row: continue
        if len(row)!=len(header): raise ValueError(f'{n}행 열 개수가 다릅니다.')
        if date_idx is not None and re.sub(r'[-./]','',row[date_idx].strip())!=day.replace('-',''):
            raise ValueError(f'{n}행 거래일 불일치')
        label=clean(row[actor])
        label=aliases.get(label,label)
        if label not in ACTORS: continue
        if label in result: raise ValueError(f'{label} 중복 행을 확인하세요.')
        item={}
        for key,(indexes,factor) in columns.items():
            sell,buy,net=[amount(row[i]) for i in indexes]
            # Rounded source units can differ by one displayed unit.
            if min(sell,buy)<0 or abs(buy-sell-net)>int(factor>1):
                raise ValueError(f'{label} 매도·매수와 순매수 불일치')
            item[key]=net*factor
        result[label]=item
    if '외국인' not in result:
        raise ValueError('외국인 단독 행이 필요합니다. 외국인합계 대신 기타외국인이 분리된 상세 표를 선택하세요.')
    if set(result)!=set(ACTORS):
        raise ValueError('외국인·기관합계·개인 행이 모두 필요합니다. 세부 기관이나 기타외국인은 합산하지 않습니다.')
    return result


def bundle(day,uploads,unit):
    if not uploads:raise ValueError('거래실적 파일을 한 개 이상 선택하세요.')
    if len(set(uploads.values()))!=len(uploads):
        raise ValueError('같은 파일을 여러 시장에 적용할 수 없습니다.')
    return dict(date=day,unit=unit,markets={m:parse(raw,day,m,unit) for m,raw in uploads.items()})
