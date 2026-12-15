"""KIS close evidence for the preview only. Keep official series immutable."""
from datetime import date
from math import isfinite
from scripts.kis_activity import amount, dated, leader_date, ranked, rank_params
from scripts.kis_quotes import QuoteError

CODES={'KOSPI':'0001','KOSDAQ':'1001'}
FAILED=(KeyError,TypeError,ValueError,IndexError,ArithmeticError,QuoteError)


def _checked_counts(row, bar, recent):
    if isinstance(row,list) and len(row)==1:row=row[0]
    if not isinstance(row,dict):raise ValueError('missing')
    if row.get('stck_bsop_date') and row['stck_bsop_date']!=bar['stck_bsop_date']:raise ValueError('date')
    close=float(row['bstp_nmix_prpr'])
    if not isfinite(close) or abs(close-float(bar['bstp_nmix_prpr']))>.005:raise ValueError('price')
    counts=[amount(row[field+'_issu_cnt']) for field in ('ascn','down','stnr')]
    if min(counts)<0 or not .85*recent<=sum(counts)<=1.15*recent or sum(counts[:2])<.25*recent:
        raise ValueError('count')
    return counts


def matching_counts(row, bar, recent):
    counts=_checked_counts(row,bar,recent)
    if isinstance(row,list):row=row[0]
    volume=amount(row['acml_vol'])
    if volume!=amount(bar['acml_vol']) or volume<=0:raise ValueError('volume')
    if row.get('acml_tr_pbmn') and bar.get('acml_tr_pbmn'):
        if amount(row['acml_tr_pbmn'])!=amount(bar['acml_tr_pbmn']):raise ValueError('amount')
    return counts


def breadth_for(call,market,day,bar,recent):
    code=CODES[market]
    args=dict(FID_COND_MRKT_DIV_CODE='U',FID_INPUT_ISCD=code)
    sources=[('indexdaily',dict(args,FID_PERIOD_DIV_CODE='D',FID_INPUT_DATE_1=day.replace('-','')),'output1'),
             ('indexquote',args,'output'),
             ('indexcategory',dict(args,FID_COND_SCR_DIV_CODE='20214',
                FID_MRKT_CLS_CODE='K' if market=='KOSPI' else 'Q',FID_BLNG_CLS_CODE='0'),'output1')]
    errors=[]
    confirmed=[]
    if bar.get('stck_bsop_date')!=day.replace('-',''):
        return None,'일봉 날짜 불일치'
    for kind,params,key in sources:
        try:
            body=call(kind,params)
            if kind=='indexdaily':
                pair=dict(dated(body['output2'],date.fromisoformat(day)))[day]
                if 'ascn_issu_cnt' in pair:
                    try:
                        # A dated daily observation directly identifies the close.
                        return _checked_counts(pair,bar,recent),''
                    except FAILED:pass
            row=body[key]
            if isinstance(row,list) and len(row)==1:row=row[0]
            counts=_checked_counts(row,bar,recent)
            try:
                return matching_counts(row,bar,recent),''
            except FAILED as exc:
                errors.append(str(exc))
            # Never substitute quote turnover for chart turnover. Require two
            # distinct quote endpoints to agree on the exact breadth tuple.
            confirmed.append((kind,counts))
            if len(confirmed)>=2:
                if any(x!=counts for _,x in confirmed):
                    return None,'한투 등락 종목 수 불일치'
                return counts,''
        except QuoteError as error:errors.append(str(error))
        except FAILED as error:
            errors.append(str(error))
    if confirmed:return None,'종가 일치 · 등락 종목 수 교차 확인 대기'
    if 'count' in errors:return None,'등락 종목 수 미확인'
    if 'volume' in errors or 'amount' in errors:return None,'일봉과 누적 거래량·대금 불일치'
    if 'price' in errors or 'date' in errors:return None,'마감일과 지수 시세 불일치'
    return None,'등락 종목 수 미수신'


def market_total(bars,history,m,day):
    common=sorted(history.keys() & bars.keys())[-5:]
    if len(common)<3 or max(common)>=day:raise ValueError('overlap')
    possible=[n for n in (1,1000,1000000,100000000) if all(
        abs(amount(bars[d]['acml_tr_pbmn'])*n/history[d][m][4]-1)<.05 for d in common)]
    if len(possible)!=1:raise ValueError('scale')
    total=amount(bars[day]['acml_tr_pbmn'])*possible[0]
    if total<=0:raise ValueError('turnover')
    return total


def concentration(call,market,day,total,listing):
    params=dict(rank_params(),FID_INPUT_ISCD=CODES[market])
    top=ranked(call('rank',params)['output'])[:10]
    members=[listing.get(r['종목코드']) for r in top]
    if len(top)!=10 or any(x and x!=market for x in members) or members.count(market)<3:
        raise ValueError('market')
    value=sum(r['거래대금(원)'] for r in top)
    if not 0<value<total or leader_date(call,top,date.fromisoformat(day))!=day:
        raise ValueError('rank')
    return [value,total]


def gather(call,day,raw,width,listing):
    result={}
    issues={}
    for m in CODES:
        bars=dict(dated(raw[m],date.fromisoformat(day)))
        recent=sum(width[max(width)][m][:3])
        counts,msg=breadth_for(call,m,day,bars[day],recent)
        result[m]=counts+[None,None] if counts else [None]*5
        if msg:
            issues[m]=msg
            continue
        try:
            total=market_total(bars,width,m,day)
            result[m][3:]=concentration(call,m,day,total,listing)
        except FAILED:
            issues[m]='상위 10개 거래대금 비중 미확인'
    return result,issues


def adr_preview(prices,width,day):
    """Require the exact 20 dates and both markets. Turnover is not an ADR input."""
    dates=sorted(prices)[-20:]
    if len(dates)!=20 or dates[-1]!=day or sorted(width)[-20:]!=dates:return None
    rows=[]
    for d in dates:
        a,b=width[d]['KOSPI'],width[d]['KOSDAQ']
        if any(len(v)<3 or any(type(i)!=int or i<0 for i in v[:3]) or sum(v[:3])<350 for v in (a,b)):return None
        u,l,f=[a[i]+b[i] for i in range(3)]
        if not 1400<=u+l+f<=5000:return None
        rows.append(dict(date=d,up=u,down=l,flat=f,universe_total=u+l+f))
    up=sum(r['up'] for r in rows)
    down=sum(r['down'] for r in rows)
    if not down:return None
    return dict(status='preview',source='KRX 19일 + 한투 마감 1일',unit='stocks',history=rows,latest_date=day,
                adr20=dict(days=20,start_date=dates[0],end_date=day,up_sum=up,down_sum=down,value_pct=round(100*up/down,2)))
