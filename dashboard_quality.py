"""Local dated evidence. No account data is sent or persisted here."""
import json
from scripts.kr_sessions import age as session_age
from pathlib import Path
from datetime import date,datetime
from zoneinfo import ZoneInfo
import streamlit as st
import pandas as pd

DATA=Path(__file__).resolve().parent/'data'
SOURCE='KRX Open API · KOSPI+KOSDAQ · 거래대금 양수 종목'

@st.cache_data(show_spinner=False,ttl=3600,max_entries=64)
def _load(path,stamp):
    return json.loads(path.read_text(encoding='utf-8'))

def cached_json(path):
    """Parse a JSON file once per (path, mtime); reruns reuse the cache."""
    path = Path(path)
    try:
        value = _load(path, path.stat().st_mtime_ns)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def saved(name):
    live=st.session_state.get('portal_snapshot') or {}
    if name in live:return live[name]
    path=DATA/(name+'.json')
    try:
        value=_load(path,path.stat().st_mtime_ns)
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError):
        return {}

def combined(h):
    rows=[]
    for day,pair in sorted(h.items()):
        if date.fromisoformat(day).weekday()>=5: raise ValueError('주말 자료')
        a,b=pair['KOSPI'],pair['KOSDAQ']
        if any(len(x)!=5 or any(type(v)!=int or v<0 for v in x) or sum(x[:3])<350 or not 0<x[3]<=x[4] for x in (a,b)):
            raise ValueError('시장 폭 원자료 불일치')
        up,down,flat=[a[i]+b[i] for i in range(3)]
        rows.append(dict(date=day,up=up,down=down,flat=flat,universe_total=up+down+flat))
    if len(rows)<20: raise ValueError('20거래일 부족')
    last=rows[-20:]
    up=sum(x['up'] for x in last)
    down=sum(x['down'] for x in last)
    if not down: raise ValueError('하락 합계 0')
    return dict(status='verified',source='공공데이터포털 · KRX 시장 폭' if st.session_state.get('portal_snapshot') else SOURCE,unit='stocks',history=rows,latest_date=last[-1]['date'],
                adr20=dict(days=20,start_date=last[0]['date'],end_date=last[-1]['date'],
                           up_sum=up,down_sum=down,value_pct=round(100*up/down,2)))

def portfolio_breadth(curve):
    try:
        h=saved('pulse_breadth')
        dates=sorted(h)[-25:]
        if len(dates)<25 or list(curve.index[-25:].strftime('%Y-%m-%d'))!=dates:
            st.caption('계좌와 KRX 시장 폭의 최근 25거래일이 일치하지 않아 쏠림 비교를 보류합니다.')
            return
        if session_age(datetime.now(ZoneInfo('Asia/Seoul')).date(),date.fromisoformat(dates[-1])) not in range(5):
            st.caption('계좌 쏠림 비교 보류 · 시세 지연')
            return
        old=combined({k:h[k] for k in dates[:-5]})['adr20']['value_pct']
        now=combined(h)['adr20']['value_pct']
        ret=100*(curve.iloc[-1]/curve.iloc[-6]-1)
        st.write(f'5거래일 포트폴리오 {ret:+.2f}% · 전체 시장 ADR20 {old:.2f} → {now:.2f}')
        if ret>0 and now<old:
            st.warning('포트폴리오는 올랐지만 ADR20은 하락했습니다. 상위 보유 종목 비중과 동반 하락 위험을 확인하세요.')
    except (KeyError,TypeError,ValueError):
        st.caption('계좌 쏠림 비교 보류 · 시장 폭 확인 필요')

def quality_rows():
    from scripts.collect_signal_close import target_day
    clock=datetime.now(ZoneInfo('Asia/Seoul'))
    today=clock.date()
    target=target_day(clock)
    rank=saved('kr_flow')
    anchor=rank.get('date') if rank.get('status')=='verified' else None
    rows=[]
    def add(label,day,note,match=True,limit=4):
        try:
            age=session_age(today,date.fromisoformat(day))
            state='미래 날짜' if age<0 else '지연' if age>limit else '기준일 다름' if match and day!=anchor else '확인'
        except (TypeError,ValueError):
            state='미확인'
        rows.append({'자료':label,'기준일':day or '—','상태':state,'범위와 출처':note})
    add('거래대금 TOP200',anchor,rank.get('source','출처 미확인'))
    u=rank.get('unified') or {}
    add('통합 거래대금',u.get('source_nxt_day') if u.get('status')=='verified_partial_nxt_sessions' else None,'KRX + NXT 정규·종가 · 대량·바스켓 제외')
    feed='금융위 공공데이터포털 · KRX 기존 이력 포함' if st.session_state.get('portal_snapshot') else 'KRX'
    for key,label in [('pulse_breadth','시장 폭'),('pulse_etf','ETF'),('krx_indices','지수 거래량')]:
        hist=saved(key)
        add(label,max(hist,default=None),f'{feed} · {len(hist)}일')
    defense=saved('kr_defense')
    add('계좌 방어',defense.get('date'),f"KRX · 시가·종가 수익률 {len(defense.get('history',{}))}일")
    add('관심 업종',saved('kr_themes').get('date'),'KRX · 자체 표본 15개 업종, 90종목')
    add('공식 업종지수',saved('kr_sectors').get('date'),'KRX · KRX 시리즈와 코스피·코스닥 업종지수')
    from rotation_ui import snapshot as rotation_snapshot
    rotation,reason=rotation_snapshot()
    add('주도주 찾기',saved('kr_rotation').get('date'),reason or 'KRX · 시장별 주도주 20개 · 5거래일 비교')
    if not rotation and rows[-1]['상태']=='확인':
        rows[-1]['상태']='비교 대기'
    tech=saved('kr_top_technicals')
    count=sum(1 for r in tech.get('rows',{}).values() if 'issue' not in r)
    add('종목 발굴',tech.get('date'),f'90거래일 추세 산출 {count}개 · {tech.get("source","확인 대기")}')
    from collections import Counter
    issues=Counter(r['issue'] for r in tech.get('rows',{}).values() if r.get('issue'))
    if issues:
        rows[-1]['범위와 출처']+=' · '+', '.join(f'{name} {n}개' for name,n in issues.items())
    if rows[-1]['상태']=='확인':
        if set(tech.get('rows',{}))!={x.get('ticker') for x in rank.get('top200',[])} or tech.get('days')!=sorted(saved('krx_indices'))[-90:]:
            rows[-1]['상태']='종목·거래일 불일치'
        elif count<200:rows[-1]['상태']=f'추세 확인 {count}/200'
    try:
        import kofia_runtime
        kofia_runtime.check_if_needed(saved('krx_indices'))
        k=kofia_runtime.display(cached_only=True)
    except (OSError, ValueError, KeyError, TypeError):
        k={}
    add('예탁금·신용융자',k.get('latest_date'),kofia_runtime.source_label(k) if k else '금융투자협회 FreeSIS',False,5)
    if rows[-1]['상태']=='확인' and k.get('latest_date')!=anchor:
        rows[-1]['상태']='공표일 차이' if anchor and k['latest_date']<anchor else '기준일 다름'
    if k is st.session_state.get('freesis_local'):rows[-1]['범위와 출처']+=' · 직접 입력'
    from night_ui import current as night, automatic, night_status
    from scripts.kis_night import session_start
    from scripts.night_quote import status as quote_status, KST
    quotes=night()
    if quotes:
        quote=quotes[-1]
        mode='사용자 CSV' if st.session_state.get('night_manual') else '비공개 수신 파일'
        add('코스피200 야간선물',quote['stamp'].date().isoformat(),mode+' · '+quote['stamp'].strftime('%H:%M:%S KST'),False)
        rows[-1]['상태']=quote_status(quote,datetime.now(KST))
    else:
        auto, issue = automatic(clock)
        item = auto[-1] if auto else None
        stamp = item['stamp'] if item else None
        add('코스피200 야간선물',stamp.date().isoformat() if stamp else None,
            ('한투 · '+stamp.strftime('%H:%M:%S KST') if stamp else '한투')+
            (' · '+issue if issue else ' · '+night_status(item,clock) if item else ''),match=False)
        if issue or not item or item['start']!=session_start(clock):
            rows[-1]['상태']='최근 회차 확인 대기'
        elif night_status(item,clock) not in ('종료 회차','야간 1분봉'):
            rows[-1]['상태']=night_status(item,clock)
    dart=saved('kr_dart_quarters')
    codes={r.get('ticker') for r in rank.get('top200',[])}
    from scripts.report_period import eligible
    raw=dart.get('rows') or {}
    if dart.get('source')!='OpenDART official periodic financial statements':
        raw={}
    period, valid=eligible(raw,codes,anchor) if anchor else ('—',{})
    good=sum(v['status']=='ok' for v in valid.values())
    part=len(valid)-good
    add('분기실적 비교',dart.get('universe_asof'),f'OpenDART {period} · 확인 {good} · 일부 {part} · 미확인 {len(codes)-len(valid)}')
    missing=Counter((raw.get(c) or {}).get('status') for c in codes-valid.keys())
    reasons={'no_corp_code':'법인코드 미연결','no_original_filing':'원공시 미확인','missing_financials':'재무항목 미확인'}
    if missing:
        rows[-1]['범위와 출처']+=' · '+', '.join(f"{reasons.get(k,'동일 분기 미확인')} {v}개" for k,v in missing.items())
    if rows[-1]['상태']=='확인' and good<len(codes):
        rows[-1]['상태']=f'전체 비교 가능 {good}/{len(codes)}'
    from krx_market_ui import current
    from krx_market_csv import MARKETS
    markets=current(anchor)
    for title,needed in [('시장 현물',MARKETS[:2]),('선물',MARKETS[2:])]:
        count=sum(m in markets for m in needed)
        if count:
            add(title,anchor,'KRX CSV · '+', '.join(m for m in needed if m in markets))
            if count<len(needed):rows[-1]['상태']='일부 시장만 확인'
        else:
            add(title+' (선택 CSV)',None,'KRX 수동 비교용 · 한투 자동 수급과 별도')
            rows[-1]['상태']='CSV 대기'
    obj=st.session_state.get('krx_import') or {}
    count=obj.get('complete_codes',0)
    add('종목별 수급' if obj else '종목별 수급 (선택 CSV)',obj.get('date'),f'KRX CSV · 세션 내 {count}개 확인' if obj else 'TOP 200에서 KRX 종목별 순매수 불러오기')
    if not obj:rows[-1]['상태']='CSV 대기'
    elif count<200 and rows[-1]['상태']=='확인':rows[-1]['상태']=f'확인 {count}/200'
    # 오래된 보관 파일: 화면 판단 경로에서 분리됐음을 한곳에 표시한다.
    for key,label in [('kr_futures_flow','선물 수급(보관)'),('kr_investor_flow','종목 수급(보관)'),
                      ('kr_market_adr20','ADR20 구파일(보관)'),('kr_market_total_flow','시장 전체 수급(보관)')]:
        obj=saved(key)
        day=obj.get('date') or obj.get('latest_date')
        rows.append({'자료':label,'기준일':day or '—','상태':'화면 미사용·보관',
                     '범위와 출처':'수집 중단·한투/KRX 경로로 대체됨 · 판단에 사용하지 않음'})
    daily={'거래대금 TOP200','통합 거래대금','시장 폭','ETF','지수 거래량','계좌 방어','관심 업종','공식 업종지수','주도주 찾기','종목 발굴'}
    for row in rows:
        if row['자료'] in daily and row['기준일']<target and (row['상태']=='확인' or row['상태'].startswith('추세 확인 ')):
            row['상태']='마감 대기'
    return pd.DataFrame(rows)

def needs_check(table):
    return ~table['상태'].isin(['확인','화면 미사용·보관','CSV 대기'])


def panel():
    table=quality_rows()
    problems=table[needs_check(table)]
    with st.expander(f'데이터 기준일 확인 · 점검 필요 {len(problems)}건'):
        st.caption('거래일과 비공식 수급 출처를 구분합니다. 거래대금 자료일과 다르거나 4거래일 초과(금투협 5거래일 초과) 시 표시합니다. 주말과 등록된 휴장일에는 직전 거래일을 기준으로 합니다.')
        st.dataframe(table,hide_index=True,use_container_width=True)
        st.download_button('자료 현황 CSV',table.to_csv(index=False).encode('utf-8-sig'),'data_status.csv','text/csv',key='data_health')
