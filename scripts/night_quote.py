"""Read only KRX-labelled KOSPI 200 night records from a personal file."""
import csv
import io
from datetime import datetime,time,timedelta
from decimal import Decimal,InvalidOperation
from zoneinfo import ZoneInfo
import re

KST=ZoneInfo('Asia/Seoul')

def validate(row,now):
    if row['출처'].strip()!='KRX' or row['시장구분'].strip() not in ('야간','야간거래'):
        raise ValueError('KRX 야간 자료만 적용됩니다.')
    product=row['상품명'].replace(' ','').upper()
    if product not in ('코스피200선물','KOSPI200선물'):raise ValueError('코스피200 선물만 선택하세요.')
    expiry=row['결제월'].strip().replace('-','')
    if not re.fullmatch(r'20[0-9]{2}(03|06|09|12)',expiry):raise ValueError('결제월은 연월 6자리로 넣어 주세요.')
    stamp=datetime.strptime(row['체결시각'].strip(),'%Y-%m-%d %H:%M:%S').replace(tzinfo=KST)
    if stamp>now or stamp.date().isoformat()<'2025-06-09':
        raise ValueError('체결 날짜를 확인하세요.')
    if time(6)<stamp.time()<time(18):raise ValueError('정규장 시세는 적용할 수 없습니다.')
    start=stamp.date() if stamp.hour>=18 else stamp.date()-timedelta(days=1)
    # Second Thursday is an upper bound. Holiday adjustments may move expiry earlier.
    first=datetime.strptime(expiry+'01','%Y%m%d').date()
    last=first+timedelta(days=7+(3-first.weekday())%7)
    if start.weekday()>4 or start>=last:raise ValueError('야간 개장일 또는 만기월을 확인하세요.')
    def value(key):
        try:
            raw=row[key].strip()
            if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?',raw):raise ValueError()
            v=Decimal(raw.replace(',',''))
            if not v.is_finite() or not 0<v<100000 or v%Decimal('0.05'):raise ValueError()
            return float(v)
        except (ValueError,InvalidOperation):raise ValueError('가격은 양수이며 0.05포인트 단위여야 합니다.') from None
    return dict(month=expiry,stamp=stamp,start=start,price=value('체결가'),
                reference=value('기준가격') if row.get('기준가격','').strip() else None)

def parse(raw,now):
    if not 0<len(raw)<=500000:raise ValueError('500KB 이하 파일만 사용하세요.')
    try:body=raw.decode('utf-8-sig')
    except UnicodeDecodeError:body=raw.decode('cp949')
    reader=csv.DictReader(io.StringIO(body),strict=True)
    header=reader.fieldnames or []
    if len(set(header))!=len(header) or not {'출처','시장구분','상품명','결제월','체결시각','체결가'}<=set(header):
        raise ValueError('필수 열을 확인하세요.')
    quotes={}
    for row in reader:
        if None in row or None in row.values():raise ValueError('열 개수가 맞지 않습니다.')
        q=validate(row,now)
        if q['stamp'] in quotes:raise ValueError('체결시각 중복')
        quotes[q['stamp']]=q
    if not quotes or len({(q['month'],q['start']) for q in quotes.values()})!=1:raise ValueError('한 회차, 한 결제월의 자료가 필요합니다.')
    if len({q['reference'] for q in quotes.values() if q['reference']})>1:raise ValueError('기준가격 불일치')
    return [quotes[k] for k in sorted(quotes)]

def status(quote,now):
    if now<quote['stamp']:return '시각 오류'
    close=datetime.combine(quote['start']+timedelta(days=1),time(6),tzinfo=KST)
    if now>=close:return '종료 회차 · 과거 체결'
    if now-quote['stamp']>timedelta(minutes=10):return '10분 초과 지연'
    return '최근 파일 체결'
