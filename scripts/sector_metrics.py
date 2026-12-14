"""Point-in-time turnover share changes. All money inputs are KRW, output in KRW 100M."""
from datetime import date
if __package__:
    from .sector_data import SECTORS,validated
    from .sector_themes import BASKETS
else:
    from sector_data import SECTORS,validated
    from sector_themes import BASKETS

EOK=100_000_000
MODES={'BASKET':'관심 업종','KRX':'KRX 업종지수','KOSPI':'코스피 업종','KOSDAQ':'코스닥 업종'}


def load_series(data,mode,calendar,today):
    if data.get('source')!='KRX Open API' or mode not in MODES:
        raise ValueError('KRX 자료 확인 대기')
    hist=data.get('history',{})
    days=sorted(hist)
    anchor=data.get('date')
    if (len(days)!=30 or days[-1]!=anchor or days!=sorted(d for d in calendar if d<=anchor)[-30:]
        or any(date.fromisoformat(d).weekday()>=5 for d in days) or date.fromisoformat(anchor)>today):
        raise ValueError('30거래일 날짜가 맞지 않아 계산을 보류합니다.')
    if mode!='BASKET':
        return {d:validated(hist[d])[mode] for d in days}
    for d in days:
        row=hist[d]
        if (set(row)!=set(BASKETS)|{'시장'} or type(row['시장'])!=int or row['시장']<=0
            or any(v is not None and (type(v)!=int or v<=0) for v in row.values())
            or sum(row[k] or 0 for k in BASKETS)>row['시장']):
            raise ValueError('관심 업종 집계 이상')
    return {d:hist[d] for d in days}


def describe(change,shift):
    if change>0 and shift>0:
        return '금액·비중 증가'
    if change<0 and shift<0:
        return '금액·비중 감소'
    if shift>0:
        return '비중만 증가'
    if change>0:
        return '금액만 증가'
    return '보합·기타'


def compare(series,n):
    if n not in (1,5,10) or len(series)<2*n:
        raise ValueError('기간 부족')
    keys=sorted(series)
    old,new=keys[-2*n:-n],keys[-n:]
    def total(days,k):
        return sum(series[d][k] for d in days)
    a,b=total(old,'시장'),total(new,'시장')
    rows=[]
    for label in series[keys[-1]]:
        if label=='시장' or any(series[d].get(label) is None for d in old+new):
            continue
        x,y=total(old,label),total(new,label)
        shift=100*(y*a-x*b)/(a*b)
        rows.append({'업종':label,'구분':describe(y-x,shift),'비중 변화(%p)':shift,
                     '현재 비중(%)':100*y/b,'이전 비중(%)':100*x/a,'일평균 증감(억원)':(y-x)/n/EOK,
                     '현재 일평균(억원)':y/n/EOK,'이전 일평균(억원)':x/n/EOK,'거래대금 증감률(%)':100*(y/x-1)})
    if not rows:
        raise ValueError('두 기간 모두 확인된 업종이 없습니다.')
    return dict(before=old,after=new,prev=a/n/EOK,now=b/n/EOK,change=100*(b/a-1),
                rows=sorted(rows,key=lambda r:-r['비중 변화(%p)']))


def members(data,group,n,stats):
    detail=data['detail'][str(n)]
    values=[]
    for c in BASKETS[group]:
        a,b=detail[c]
        if type(a)!=int or type(b)!=int or min(a,b)<=0:
            raise ValueError('구성 종목 거래대금 미확인')
        values.append({'종목명':data['names'][c],'종목코드':c,'일평균 증감(억원)':(b-a)/EOK,
                       '현재 일평균(억원)':b/EOK,'이전 일평균(억원)':a/EOK,
                       '증감률(%)':100*(b/a-1)})
    group_row=next(row for row in stats['rows'] if row['업종']==group)
    for col in ('현재 일평균(억원)','이전 일평균(억원)'):
        if abs(sum(v[col] for v in values)-group_row[col])*EOK>len(values):
            raise ValueError('구성 종목 합계 불일치')
    return sorted(values,key=lambda r:-r['일평균 증감(억원)'])
