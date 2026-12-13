"""Read FSC market prices directly, never log URLs, credentials or raw responses."""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import json
import re
from urllib.parse import unquote, urlencode
from urllib.request import HTTPRedirectHandler, build_opener
from zoneinfo import ZoneInfo

KST=ZoneInfo('Asia/Seoul')
SOURCE='금융위원회 공공데이터포털 · 한국거래소'
ENDPOINTS={
    'stock':'GetStockSecuritiesInfoService_V2/getStockPriceInfo_V2',
    'index':'GetMarketIndexInfoService_V2/getStockMarketIndex_V2',
    'etf':'GetSecuritiesProductInfoService_V2/getETFPriceInfo_V2',
}

class PortalError(ValueError):
    pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

class Client:
    def __init__(self,key,opener=None):
        self._key=unquote(key.strip())
        if not self._key: raise PortalError('공공데이터포털 인증키 설정 필요')
        self._http=opener or build_opener(NoRedirect())

    def fetch(self,kind,day):
        stamp=date.fromisoformat(day).strftime('%Y%m%d')
        url='https://apis.data.go.kr/1160100/'+ENDPOINTS[kind]
        rows=[]
        total=None
        for page in range(1,101):
            query=urlencode(dict(serviceKey=self._key,resultType='json',basDt=stamp,
                                 numOfRows=1000,pageNo=page))
            try:
                with self._http.open(url+'?'+query,timeout=30) as r:
                    response=json.loads(r.read(16_000_000))['response']
                code=str(response['header']['resultCode'])
                if code in ('03','3'):return [] if not rows else self.incomplete()
                if code not in ('00','0','0000'):
                    raise PortalError(f'{kind} 활용 승인·인증키·호출량을 확인하세요.')
                body=response['body']
                count=int(body['totalCount'])
                if total is None:total=count
                if count!=total or not 0<=total<=20000 or int(body.get('pageNo',page))!=page:
                    self.incomplete()
                block=(body.get('items') or {}).get('item') or []
                if isinstance(block,dict):block=[block]
                if not isinstance(block,list) or any(str(x.get('basDt'))!=stamp for x in block):
                    raise PortalError(f'{kind} 거래일 불일치')
                rows.extend(block)
                if len(rows)==total:return rows
                if not block or len(rows)>total:self.incomplete()
            except PortalError:
                raise
            except Exception:
                # HTTP exception strings can contain the entire serviceKey query.
                raise PortalError(f'{kind} 응답 확인 실패 · 인증·승인·통신 상태 확인') from None
        self.incomplete()

    @staticmethod
    def incomplete():
        raise PortalError('포털 페이지 누락 또는 중복')

def number(value,decimal=False):
    try:
        v=Decimal(str(value).replace(',','').strip())
        if not v.is_finite() or abs(v)>10**22 or (not decimal and v!=int(v)):
            raise ValueError
        return float(v) if decimal else int(v)
    except (InvalidOperation,ValueError,OverflowError):
        raise PortalError('시세 숫자 오류') from None

def ticker(x):
    code=str(x.get('srtnCd','')).strip().removeprefix('A')
    if not re.fullmatch('[0-9]{4}[0-9A-Z][0-9]',code):
        raise PortalError('단축코드 형식 오류')
    return code

def stocks(raw):
    """One market-wide file feeds TOP200 and breadth. KONEX is out of scope."""
    from scripts.collect_kr_flow import validate_universe
    universe=[]
    moves={'KOSPI':[],'KOSDAQ':[]}
    seen=set()
    for x in raw:
        market=str(x.get('mrktCls') or x.get('mrktCtg') or '').strip().upper()
        market={'유가증권':'KOSPI','코스피':'KOSPI','코스닥':'KOSDAQ','코넥스':'KONEX'}.get(market,market)
        if market=='KONEX':continue
        if market not in moves:raise PortalError('시장 분류 오류')
        code=ticker(x)
        if code in seen:raise PortalError('주식 중복')
        seen.add(code)
        amount=number(x['trPrc'])
        if amount==0:continue
        name=str(x.get('itmsNm') or '').strip()
        if not name:raise PortalError('종목명 누락')
        moves[market].append((number(x['vs']),amount))
        universe.append(dict(ticker=code,name=name,market=market,close=number(x['clpr']),
                             traded_krw=amount,foreign_net_krw=None,institution_net_krw=None))
    top=validate_universe(universe,'공공데이터포털')
    breadth={}
    for m,values in moves.items():
        if len(values)<350:raise PortalError('시장별 종목 수 부족')
        amounts=sorted((a for _,a in values),reverse=True)
        breadth[m]=[sum(v>0 for v,_ in values),sum(v<0 for v,_ in values),
                    sum(v==0 for v,_ in values),sum(amounts[:10]),sum(amounts)]
    return top,breadth,universe

def indices(raw):
    pair={}
    for market,names in [('KOSPI',('코스피','코스피지수','KOSPI')),('KOSDAQ',('코스닥','코스닥지수','KOSDAQ'))]:
        hits=[x for x in raw if str(x['idxNm']).strip().replace(' ','').upper() in names]
        if len(hits)!=1:raise PortalError('대표 지수 누락 또는 중복')
        x=hits[0]
        close,low,vol=number(x['clpr'],True),number(x['lopr'],True),number(x['trqu'])
        if not 0<low<=close or vol<=0:raise PortalError('지수 저가·종가·거래량 불일치')
        pair[market]=[close,low,vol]
    return pair

def etfs(raw):
    out={}
    for x in raw:
        code=ticker(x)
        units=number(x['stLstgCnt'])
        nav=None if x['nav'] in (None,'','-') else number(x['nav'],True)
        traded=number(x['trPrc'])
        if code in out or units<0 or traded<0 or (nav is not None and nav<0) or not x.get('itmsNm'):
            raise PortalError('ETF 종목·좌수·거래대금 오류')
        out[code]=[x['itmsNm'],units,nav,traded]
    if len(out)<300:raise PortalError('ETF 종목 수 부족')
    return out

def ready_day(now):
    k=now.astimezone(KST)
    day=k.date()
    if k.weekday()>=5 or k.hour<13:
        day-=timedelta(days=1)
        while day.weekday()>4:day-=timedelta(days=1)
    day-=timedelta(days=1)
    while day.weekday()>4:day-=timedelta(days=1)
    return day

def compare(snapshot,baseline):
    """Compare only matching sessions. Never silently infer a unit conversion."""
    day=snapshot['kr_flow']['date']
    checks=[]
    rank=baseline['kr_flow']
    if rank.get('date')==day:
        def prices(data):
            return [(x['ticker'],x['market'],x['close'],x['traded_krw']) for x in data['top200']]
        if prices(rank)!=prices(snapshot['kr_flow']):raise PortalError('TOP200 종가·거래대금·순위 불일치')
        checks.append('TOP200')
    for key,label in [('krx_indices','지수'),('pulse_breadth','시장 폭')]:
        if day in baseline[key]:
            if baseline[key][day]!=snapshot[key][day]:raise PortalError(label+' 대조 불일치')
            checks.append(label)
    old=baseline['pulse_etf'].get(day)
    if old:
        new=snapshot['pulse_etf'][day]
        if set(old)!=set(new) or any(old[k][1:]!=new[k][1:] for k in old):
            raise PortalError('ETF 좌수·NAV·거래대금 불일치')
        checks.append('ETF')
    return checks

def read_day(client,day):
    from scripts.collect_kr_flow import build_unified_top200
    raw=client.fetch('stock',day)
    if not raw:return None
    top,breadth,universe=stocks(raw)
    idx=client.fetch('index',day)
    etf=client.fetch('etf',day)
    if not idx or not etf:raise PortalError('지수 또는 ETF 갱신 대기')
    rank=dict(date=day,date_quality='official_requested_date',status='verified',source=SOURCE,
              source_url='https://www.data.go.kr/data/15094808/openapi.do',top200=top,
              collected_at_kst=datetime.now(KST).isoformat(timespec='seconds'),
              unified=build_unified_top200(universe,day))
    return dict(kr_flow=rank,krx_indices={day:indices(idx)},pulse_etf={day:etfs(etf)},
                pulse_breadth={day:breadth})

HISTORY={'krx_indices':260,'pulse_etf':22,'pulse_breadth':32}

def refresh(client,base,now):
    last=date.fromisoformat(base['kr_flow']['date'])
    end=ready_day(now)
    start=min(end,last)
    if (end-start).days>14:raise PortalError('기준일 공백이 14일을 초과해 이력 복구 필요')
    pending={k:dict(base[k]) for k in HISTORY}
    checked=None
    latest=None
    for offset in range((end-start).days+1):
        d=start+timedelta(days=offset)
        if d.weekday()>4:continue
        day=d.isoformat()
        snap=read_day(client,day)
        if not snap:
            if day in base['krx_indices'] or client.fetch('index',day):
                raise PortalError('주식 시세 갱신 대기')
            continue
        if checked is None:
            checks=compare(snap,base)
            if not checks:raise PortalError('같은 거래일의 비교 자료 없음')
            checked=(day,checks)
        if d<last:continue
        for key in HISTORY:pending[key].update(snap[key])
        latest=snap['kr_flow']
    if not latest:raise PortalError('기존 기준일보다 최신이거나 같은 포털 자료 대기 중')
    day=latest['date']
    for k,n in HISTORY.items():
        pending[k]={d:pending[k][d] for d in sorted(pending[k])[-n:]}
        if max(pending[k])!=day:raise PortalError('기준일 역행 또는 불일치')
    return dict(pending,kr_flow=latest),checked

def technicals(snapshot,fetch_bars,progress):
    """Only explicit on-demand refreshes need 90 days of stock bars."""
    from scripts.krx_technicals import metrics
    rank=snapshot['kr_flow']
    idx=snapshot['krx_indices']
    days=sorted(idx)[-90:]
    if len(days)!=90 or days[-1]!=rank['date']:raise PortalError('공통 지수 이력 부족')
    rows={}
    history=[]
    for i,d in enumerate(days):
        history.append(fetch_bars(d))
        progress((i+1)/90)
    for stock in rank['top200']:
        code=stock['ticker']
        market=stock['market']
        bars=[item.get(code) for item in history]
        if not bars[-1] or bars[-1][2]!=stock['close']:raise PortalError('종가 대조 실패')
        rows[code]=dict(market=market,close=stock['close'],**metrics(bars,[idx[d][market][0] for d in days]))
    if len(rows)!=200 or sum('issue' not in v for v in rows.values())<100:
        raise PortalError('90일 비교 가능 종목 부족')
    return dict(date=days[-1],days=days,start=days[0],rows=rows,source=SOURCE)

def bars(raw):
    result={}
    for row in raw:
        if number(row['trPrc'])<=0:continue
        code=ticker(row)
        high,low,close,move=(number(row[k]) for k in ('hipr','lopr','clpr','vs'))
        if code in result:raise PortalError('종목 중복')
        if high>=close>=low>0:result[code]=[high,low,close,move]
    if len(result)<1000:raise PortalError('일별 시세 누락')
    return result
