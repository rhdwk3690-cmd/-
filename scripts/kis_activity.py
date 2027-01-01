"""Validated KIS public market data. Never request an account, order or balance."""
from datetime import datetime, timedelta
from decimal import Decimal
from math import isfinite
import re
from time import monotonic

from scripts.kis_quotes import KST, QUOTES, QuoteError, market_window

MARKETS={'코스피':('0001','KSP','KOSPI'), '코스닥':('1001','KSQ','KOSDAQ')}
GROUPS={'외국인':'frgn','기관':'orgn','개인':'prsn'}
ROUTES={
    'indexdaily': ('inquire-index-daily-price','FHPUP02120000'),
    'indexquote': ('inquire-index-price','FHPUP02100000'),
    'indexcategory': ('inquire-index-category-price','FHPUP02140000'),
    'indexbars': ('inquire-daily-indexchartprice','FHKUP03500100'),
    'indexminute': ('inquire-time-indexchartprice','FHKUP03500200'),
    'market': ('inquire-investor-daily-by-market','FHPTJ04040000'),
    'funds': ('mktfunds','FHKST649100C0'),
    'stock': ('inquire-investor','FHKST01010900'),
    'rank': ('volume-rank','FHPST01710000'),
    'bars': ('inquire-daily-itemchartprice','FHKST03010100'),
}

def amount(x):
    s=str(x).strip()
    if not re.fullmatch(r'[+-]?[0-9]{1,19}(?:\.0+)?',s):
        raise ValueError('amount')
    return int(Decimal(s))

def trade_date(x,today):
    s=str(x).strip()
    if not re.fullmatch('[0-9]{8}',s): raise ValueError('date')
    day=datetime.strptime(s,'%Y%m%d').date()
    if day>today or day.weekday()>=5: raise ValueError('date')
    return day.isoformat()

def dated(items,today,field='stck_bsop_date'):
    if not isinstance(items,list): raise ValueError('list')
    seen=set()
    for r in items:
        if not isinstance(r,dict): raise ValueError('row')
        if r.get(field) in ('','00000000',None): continue
        day=trade_date(r[field],today)
        if day in seen: raise ValueError('duplicate')
        seen.add(day)
        yield day,r

def flows(items,today,indices=None):
    result=[]
    for day,r in dated(items,today):
        if not any(r.get(x+'_ntby_tr_pbmn') not in ('',None) for x in GROUPS.values()):continue
        raw=[amount(r[x+'_ntby_tr_pbmn']) for x in GROUPS.values()]
        if not any(raw) and not any(str(r.get(x+'_ntby_qty','0')).strip() not in ('','0') for x in GROUPS.values()):
            continue
        if indices is not None:
            # Market codes must agree with matching historical KRX index levels.
            price=float(r['bstp_nmix_prpr'])
            if not isfinite(price) or price<=0:raise ValueError('index')
            if day in indices and abs(indices[day]-price)>.051:
                raise QuoteError('시장별 지수 대조 대기')
        else:
            price=amount(r['stck_clpr'])
            if price<=0:continue
            # Cross-check million-won gross amounts against volume and closing price.
            for x in GROUPS.values():
                for side in ('shnu','seln'):
                    qty=amount(r[x+'_'+side+'_vol'])
                    cash=amount(r[x+'_'+side+'_tr_pbmn'])
                    if min(qty,cash)<0:raise ValueError('gross')
                    if cash>=10 and not 0.4*price*qty<=cash*1e6<=2.5*price*qty:
                        raise QuoteError('종목 수급 금액 단위 확인 대기')
        result.append({'기준일':day,**dict(zip(GROUPS,[a/100 for a in raw]))})
    if not result:raise QuoteError('해당 거래일 수급 미게시')
    return sorted(result,key=lambda r:r['기준일'],reverse=True)[:30]

def balances(items,today,history):
    # Resolve each field independently using matching official FreeSIS dates.
    official={r['date']:r for r in history}
    pairs=[]
    for d,r in dated(items,today,'bsop_date'):
        if any(r.get(x) in (None,'') for x in ('cust_dpmn_amt','crdt_loan_rmnd')):continue
        a,b=amount(r['cust_dpmn_amt']),amount(r['crdt_loan_rmnd'])
        if min(a,b)>0:pairs.append((d,a,b))
    if not pairs:raise QuoteError('예탁금·신용융자 동시 공표 대기')
    paired=sorted([row for row in pairs if row[0] in official],reverse=True)[:5]
    if len(paired)<2:raise QuoteError('금투협과 대조할 공통 기준일 부족')
    factors=[]
    for i,k in enumerate(('deposit_million_krw','credit_million_krw'),1):
        valid=[s for s in (1,.01,.0001,.00000001) if sum(
            abs(row[i]*s-official[row[0]][k]/100)<=max(2.,official[row[0]][k]/100*.0001)
            for row in paired)>=max(2,len(paired)-1)]
        if len(valid)!=1:raise QuoteError('금투협 예탁금 단위 대조 대기' if i==1 else '금투협 신용잔고 단위 대조 대기')
        factors.append(valid[0])
    rows=[]
    for day,a,b in sorted(pairs,reverse=True):
        dep,credit=round(a*factors[0],2),round(b*factors[1],2)
        if not 10000<dep<10000000 or not 1000<credit<5000000:raise ValueError('range')
        rows.append({'기준일':day,'예탁금':dep,'신용융자':credit})
    return rows[:30]

def ranked(items):
    out=[]
    seen=set()
    for r in items:
        if not isinstance(r,dict):raise ValueError('row')
        code=str(r['mksc_shrn_iscd']).strip()
        # Some thin price buckets end with empty slots instead of fewer rows.
        if not code and all(str(r.get(x,'')).strip() in ('','0') for x in
                            ('hts_kor_isnm','stck_prpr','acml_tr_pbmn','acml_vol')):continue
        if not re.fullmatch('[0-9]{4}[0-9A-Z]{2}',code) or code in seen:raise ValueError('ticker')
        name=str(r['hts_kor_isnm']).strip()
        if not name or name[0] in '=+-@' or len(name)>70:raise ValueError('name')
        price=amount(r['stck_prpr'])
        value=amount(r['acml_tr_pbmn'])
        vol=amount(r['acml_vol'])
        if min(value,price,vol)<=0:continue
        if not .4*price*vol<=value<=2.5*price*vol:raise QuoteError('거래대금 단위 확인 대기')
        seen.add(code)
        out.append({'종목코드':code,'종목명':name,'가격(원)':price,'거래대금(원)':value,'거래량(주)':vol})
    if not out:raise QuoteError('거래대금 순위 응답 대기')
    return sorted(out,key=lambda r:-r['거래대금(원)'])[:200]

def request(feed,key,secret,kind,params,cont=''):
    path,tr=ROUTES[kind]
    with feed.lock:
        feed._auth(key,secret)
        return feed._request(QUOTES+path,params=params,headers={
            'authorization':'Bearer '+feed.token,'appkey':key,'appsecret':secret,
            'tr_id':tr,'tr_cont':cont,'custtype':'P','content-type':'application/json; charset=utf-8'})

if __package__:
    from . import kr_sessions as sessions_kr
else:
    import kr_sessions as sessions_kr

def fetch(call,kind,symbol,now,reference):
    today=now.date()
    target=sessions_kr.session(today-timedelta(days=int(now.hour<sessions_kr.LATE_OPEN.get(today,9))))
    stamp=target.strftime('%Y%m%d')
    if kind=='market':
        code,mkt,idx=MARKETS[symbol]
        raw=call(kind,dict(FID_COND_MRKT_DIV_CODE='U',FID_INPUT_ISCD=code,
              FID_INPUT_ISCD_1=mkt,FID_INPUT_ISCD_2=code,FID_INPUT_DATE_1=stamp,FID_INPUT_DATE_2=stamp))
        return flows(raw['output'],today,{d:v[idx][0] for d,v in reference.items()}),None
    if kind=='funds':
        raw=call(kind,{'FID_INPUT_DATE_1':''})
        return balances(raw['output'],today,reference),None
    if kind=='stock':
        if not re.fullmatch('[0-9]{4}[0-9A-Z]{2}',symbol):raise ValueError('code')
        raw=call(kind,dict(FID_COND_MRKT_DIV_CODE='J',FID_INPUT_ISCD=symbol))
        return flows(raw['output'],today),None
    if kind!='rank':raise ValueError('unsupported')
    params=rank_params()
    items=[]
    for page in range(7):
        raw=call(kind,params,'N' if page else '')
        chunk=raw['output']
        if not chunk or (items and items[0]['mksc_shrn_iscd']==chunk[0]['mksc_shrn_iscd']):break
        items.extend(chunk)
        if len(items)>=200 or raw.get('_more')!='M':break
    rows=ranked(items)
    return rows,leader_date(call,rows,today)

def rank_params():
    return dict(FID_COND_MRKT_DIV_CODE='J',FID_COND_SCR_DIV_CODE='20171',FID_INPUT_ISCD='0000',
                FID_DIV_CLS_CODE='0',FID_BLNG_CLS_CODE='3',FID_TRGT_CLS_CODE='111111111',
                FID_TRGT_EXLS_CLS_CODE='0000001100',FID_INPUT_PRICE_1='',FID_INPUT_PRICE_2='',
                FID_VOL_CNT='',FID_INPUT_DATE_1='')

def leader_date(call,rows,today):
    # A rank response carries no trading date. Verify the leader against a dated KRX bar.
    lead=rows[0]
    verified=None
    try:
        bars=call('bars',dict(FID_COND_MRKT_DIV_CODE='J',FID_INPUT_ISCD=lead['종목코드'],
              FID_INPUT_DATE_1=(today-timedelta(days=12)).strftime('%Y%m%d'),
              FID_INPUT_DATE_2=today.strftime('%Y%m%d'),FID_PERIOD_DIV_CODE='D',FID_ORG_ADJ_PRC='1'))
        d,b=max(dated(bars['output2'],today),key=lambda pair:pair[0])
        if amount(b['acml_tr_pbmn'])==lead['거래대금(원)'] and amount(b['stck_clpr'])==lead['가격(원)']:
            verified=d
    except (KeyError,TypeError,ValueError,QuoteError):
        pass
    return verified


def expanded_rank(call,initial,day,now,limit=200):
    """Certify the closing top 200 by merging non-overlapping price intervals.
    A full bucket may hide a stock above the cutoff. Subdivide it or fail closed.
    """
    if not day or market_window(now) or len(initial)!=30:
        raise QuoteError('장 마감 후 1위 일봉이 일치할 때만 순위를 확장합니다.')
    bounds=[0,10000,17500,28500,41000,65000,86000,130000,185000,320000,None]
    buckets={}
    start=monotonic()
    def bucket(lo,hi):
        if monotonic()-start>48:raise QuoteError('순위 확장 시간 초과')
        params=rank_params()
        params.update(FID_INPUT_PRICE_1=str(lo) if lo else '',FID_INPUT_PRICE_2=str(hi) if hi else '')
        label=f'{lo:,}원 이상'
        try:
            items=call('rank',params)['output']
            if not isinstance(items,list) or not items:raise QuoteError('가격대별 순위 응답 부족')
            rows=ranked(items)
        except (KeyError,TypeError,ValueError) as exc:
            reason={'ticker':'종목코드','name':'종목명','amount':'거래 수치','row':'행'}.get(str(exc),'필드')
            raise QuoteError(f'{label} 구간 · {reason} 확인 대기') from None
        if any(r['가격(원)']<lo or (hi and r['가격(원)']>hi) for r in rows):
            raise QuoteError('가격대별 순위 범위 확인 대기')
        buckets[lo,hi]=rows
    for lo,hi in zip(bounds,bounds[1:]):
        bucket(lo+1 if lo else 0,hi)
    for split in range(5):
        rows=sorted((r for b in buckets.values() for r in b),key=lambda r:-r['거래대금(원)'])
        if len({r['종목코드'] for r in rows})!=len(rows) or len(rows)<limit:
            raise QuoteError('중복 또는 조회 종목 수 부족')
        cutoff=rows[limit-1]['거래대금(원)']
        unresolved=[k for k,v in buckets.items() if len(v)>=30 and v[-1]['거래대금(원)']>=cutoff]
        if not unresolved:break
        if split>=4:raise QuoteError('200위 경계 순위 대조 대기')
        lo,hi=unresolved[0]
        prices=sorted(r['가격(원)'] for r in buckets.pop((lo,hi)))
        mid=prices[len(prices)//2]
        if mid==prices[-1]:raise QuoteError('동일 가격 순위 확인 대기')
        bucket(lo,mid)
        bucket(mid+1,hi)
    # Reject mixed sessions or stale quotes, including the open during collection.
    current=ranked(call('rank',rank_params())['output'])
    if (current!=initial or rows[:30]!=initial or leader_date(call,current,now.date())!=day
            or market_window(now+timedelta(seconds=monotonic()-start))):
        raise QuoteError('수집 중 순위 변동 · 기본 순위만 표시합니다.')
    return rows[:limit]
