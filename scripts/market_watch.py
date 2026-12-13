"""End-of-day diagnostics. No price targets, synthetic observations or trade signals."""
from datetime import date
from math import isfinite

def evaluate(market,prices,breadth,audit,anchor,today):
    dates=sorted(prices)[-25:]
    if len(dates)!=25 or dates!=sorted(breadth)[-25:] or dates[-1]!=anchor:
        raise ValueError('지수와 시장 폭의 최근 25거래일 또는 TOP200 자료일 불일치')
    if not 0<=(today-date.fromisoformat(anchor)).days<=4 or any(date.fromisoformat(d).weekday()>4 for d in dates):
        raise ValueError('거래일 지연 또는 날짜 오류')
    dd=audit.get('dd_count')
    if audit.get('status')!='verified' or audit.get('date')!=anchor or type(dd)!=int or not 0<=dd<=25:
        raise ValueError('매도 압력 독립 검증 대기')
    closes=[prices[d][market][0] for d in dates]
    if not all(type(x) in (int,float) and isfinite(x) and x>0 for x in closes):raise ValueError('지수 종가 오류')
    rows=[breadth[d][market] for d in dates]
    for row in rows:
        if len(row)!=5 or any(type(x)!=int or x<0 for x in row) or sum(row[:3])<350 or not 0<row[3]<=row[4]:
            raise ValueError('시장 폭 또는 거래대금 오류')
    def adr(rr):
        down=sum(r[1] for r in rr)
        if not down:raise ValueError('하락 종목 수 확인 필요')
        return 100*sum(r[0] for r in rr)/down
    def share(row):return 100*row[3]/row[4]
    now=adr(rows[-20:])
    delta=now-adr(rows[:20])
    shift=share(rows[-1])-share(rows[-6])
    avg=sum(closes[-20:])/20
    prev=sum(closes[:20])/20
    day_return=100*(closes[-1]/closes[-2]-1)
    week=100*(closes[-1]/closes[-6]-1)
    draw=100*(closes[-1]/max(closes[-20:])-1)
    evidence=[
        ('추세 이탈',closes[-1]<avg and avg<prev,f'종가 {closes[-1]:,.2f} · 20일선 {avg:,.2f} · 5일 전 {prev:,.2f}','종가가 20일선 아래이고 20일선도 5일 전보다 하락'),
        ('매도 압력',dd>=4,f'유효 DD {dd}회','최근 25거래일 유효 매도 집중일 4회 이상'),
        ('시장 폭 약화',now<90 and delta<0,f'ADR20 {now:.1f}% · 5일 변화 {delta:+.1f}%p','ADR20 90% 미만이면서 5일 전보다 하락'),
        ('상승 쏠림',week>0 and delta<0 and shift>=2,f'지수 {week:+.2f}% · 상위 10종목 비중 {shift:+.2f}%p','5일간 지수 상승·ADR20 하락·상위 10종목 거래대금 비중 2%p 이상 증가')]
    hits=[label for label,flag,*_ in evidence if flag]
    shock=closes[-1]<=closes[-2]*0.97
    level='급락 발생' if shock else '경계' if len(hits)>=3 else '주의' if len(hits)>=2 or '상승 쏠림' in hits else '관찰'
    return dict(day=anchor,level=level,hits=hits,evidence=evidence,move=day_return,draw=draw)
