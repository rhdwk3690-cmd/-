"""Dated TOP200 screen. Use company reports and official index sessions without network calls."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
import math

import pandas as pd
import streamlit as st
from dashboard_notes import note

from dashboard_quality import saved

BOTH='매출·영업이익 동반 증가'
GROWTH=[BOTH,'영업이익 전분기 증가','영업이익 흑자전환','실적 조건 해제']
R20='20일 RS(%p)'
R60='60일 RS(%p)'
VOL='ATR(%)'
FIN=['매출 YoY(%)','매출 QoQ(%)','영업이익 YoY(%)','영업이익 QoQ(%)']
TECH={R60:'rs60',R20:'rs20','+DI':'plus','-DI':'minus','ADX':'adx',VOL:'atr_pct','ATR(원)':'atr','60일 수익률(%)':'ret60','20일 수익률(%)':'ret20'}
def number(value):
    return type(value) in (int,float) and math.isfinite(value)


def assemble(rank,idx,signals,dart,*,preview=False):
    day=rank.get('date')
    stocks=rank.get('top200') or []
    expected=('preview','kis_close') if preview else ('verified','official_requested_date')
    if not day or (rank.get('status'),rank.get('date_quality'))!=expected:
        raise ValueError('KRX 공식 거래대금 순위 수집 대기 중입니다.')
    from scripts.data_portal import SOURCE
    sources=('KIS close',) if preview else ('KRX Open API',SOURCE)
    if signals.get('source') not in sources or signals.get('date')!=day or len(idx)<90 or signals.get('days')!=sorted(idx)[-90:] or max(idx)!=day:
        raise ValueError(f'기준일 일치 대기 · TOP200 {day} / 지수 {max(idx,default="미수집")} / 추세 {signals.get("date","미수집")}')
    rows=signals.get('rows') or {}
    if len(stocks)!=200 or len(rows)!=200 or {r['ticker'] for r in stocks}!=set(rows):
        raise ValueError('순위와 추세의 종목 구성이 다릅니다.')
    facts=dart.get('rows',{}) if dart.get('source')=='OpenDART official periodic financial statements' else {}
    from scripts.report_period import eligible
    target, facts=eligible(facts, [s['ticker'] for s in stocks],day)
    result=[]
    for pos,stock in enumerate(stocks,1):
        code=stock['ticker']
        t=rows[code]
        if t.get('market')!=stock['market'] or t.get('close')!=stock['close']:
            raise ValueError('종가 또는 시장 구분이 다릅니다. 갱신을 기다려 주세요.')
        report=facts.get(code,{})
        if (report.get('status') not in ('ok','partial') or report.get('code')!=code
            or not report.get('filing_date') or date.fromisoformat(report['filing_date'])>date.fromisoformat(day)):
            report={}
        item={'종목명':stock['name'],'종목코드':code,'시장':stock['market'],'거래대금 순위':pos,
              '종가(원)':stock['close'],'거래대금(억)':stock['traded_krw']/1e8,'기준일':day,
              '공시분기':report.get('period'),'공시일':report.get('filing_date'),
              '재무범위':{'CFS':'연결','OFS':'별도'}.get(report.get('fs_div'),'미확인'),
              '영업이익 전년 동기':report.get('op_yoy_status') or '미확인',
              '영업이익 전분기':report.get('op_qoq_status') or '미확인',
              '실적 자료':{'ok':'확인','partial':'일부'}.get(report.get('status'),'미확인')}
        for k,f in zip(FIN,['revenue_yoy_pct','revenue_qoq_pct','op_yoy_pct','op_qoq_pct']):
            item[k]=report.get(f) if number(report.get(f)) else None
        for label,field in [('영업이익률(%)','margin_pct'),('이익률 QoQ(%p)','margin_qoq_pp'),('이익률 YoY(%p)','margin_yoy_pp')]:
            item[label]=report.get(field) if number(report.get(field)) else None
        receipt=str(report.get('receipt') or '')
        item['공시 원문']='https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+receipt if receipt.isascii() and receipt.isdigit() and len(receipt)==14 else ''
        issue=t.get('issue')
        if not issue and (not all(number(t.get(k)) for k in TECH.values()) or t['atr']<=0
                          or abs(t['atr_pct']-100*t['atr']/stock['close'])>1e-6):
            issue='지표 검증 보류'
        item['추세 자료']=issue or '확인'
        for k,f in TECH.items(): item[k]=None if issue else t[f]
        result.append(item)
    frame=pd.DataFrame(result)
    for key in FIN+list(TECH)+['영업이익률(%)','이익률 QoQ(%p)','이익률 YoY(%p)']:
        frame[key]=pd.to_numeric(frame[key],errors='coerce')
    frame.attrs["target_period"]=target
    return frame


def evaluate(frame,mode,horizon,cutoff,cap,*,dual=False,absolute=False,margin=False):
    df=frame.copy()
    if mode==BOTH:
        earnings=df[FIN].gt(0).all(axis=1)
    elif mode==GROWTH[1]: earnings=df[FIN[-1]].gt(0)
    elif mode==GROWTH[2]: earnings=df['영업이익 전분기'].eq('흑자전환')
    else: earnings=pd.Series(True,index=df.index)
    if margin:earnings &= df['이익률 QoQ(%p)'].gt(0) & df['이익률 YoY(%p)'].gt(0)
    valid=df['추세 자료'].eq('확인')
    rs=df[horizon].gt(0)
    if dual:rs &= df[R20].gt(0) & df[R60].gt(0)
    if absolute:rs &= df['20일 수익률(%)'].gt(0)
    di=df['+DI']>df['-DI']
    adx=df['ADX']>=cutoff
    risk=df[VOL].le(cap) if cap else valid
    passed=pd.Series(True,index=df.index)
    df['판정']='충족'
    counts=[]
    for ok,reason in [(earnings,'실적 미충족·자료 부족'),(valid,'추세 자료 부족'),(rs,'시장 대비 약세 또는 동일'),(di,'+DI 우위 아님'),(adx,'ADX 기준 미달'),(risk,'ATR 상한 초과')]:
        df.loc[passed & ~ok,'판정']=reason
        passed &= ok
        counts.append(int(passed.sum()))
    if absolute:
        df.loc[earnings & valid & ~df['20일 수익률(%)'].gt(0),'판정']='20일 수익률 0% 이하'
    if mode!=GROWTH[-1]:
        missing=df['실적 자료'].eq('미확인') | df['영업이익 전분기'].eq('미확인')
        if mode==BOTH:
            missing |= df['영업이익 전년 동기'].eq('미확인') | df[FIN[:2]].isna().any(axis=1)
        df.loc[~earnings,'판정']='실적 조건 미충족'
        df.loc[~earnings & missing,'판정']='실적 자료 부족'
    if margin:
        missing=df[['이익률 QoQ(%p)','이익률 YoY(%p)']].isna().any(axis=1)
        improved=df[['이익률 QoQ(%p)','이익률 YoY(%p)']].gt(0).all(axis=1)
        df.loc[~improved & ~missing & df['판정'].ne('실적 자료 부족'),'판정']='영업이익률 개선 미충족'
        df.loc[missing,'판정']='영업이익률 자료 부족'
    return df,counts


def reset_filters():
    st.session_state.update(scan_mode=BOTH,scan_market='전체',scan_rs=R60,scan_adx=20,scan_cap=0.,
                            scan_query='',scan_view='조건 충족',scan_columns=False,scan_dual=False,scan_positive=False,scan_margin=False)


def render():
    from portal_ui import technical_panel
    technical_panel()
    try:
        from broker_screen import current
        scan=current('kr_top_technicals')
        label='한투 잠정' if scan else 'KRX'
        rank,indices,prices=scan[:3] if scan else (saved('kr_flow'),saved('krx_indices'),saved('kr_top_technicals'))
        data=assemble(rank,indices,prices,saved('kr_dart_quarters'),preview=bool(scan))
        day=prices['date']
        lag=(datetime.now(ZoneInfo('Asia/Seoul')).date()-date.fromisoformat(day)).days
        if lag<0 or lag>4:
            st.warning(f'{day} 기준 · 시세 갱신 전까지 필터 판정을 보류합니다.')
            return
    except (ValueError,TypeError,AttributeError,KeyError) as exc:
        st.warning('자료 확인이 필요합니다. '+str(exc)[:160])
        return
    status=data['실적 자료']
    st.caption(f"OpenDART {data.attrs['target_period']} · 확인 {status.eq('확인').sum()}개 · 일부 {status.eq('일부').sum()}개 · 미확인 {status.eq('미확인').sum()}개")
    st.caption(f'{label} {day} 종가 · 추세 확인 {data["추세 자료"].eq("확인").sum()}/200개 · 거래대금 순위는 NXT 제외')
    result_slot=st.container()
    with st.expander('실적·상대강도·추세 조건 설정'):
        filters=st.container()
    a,b=filters.columns([2,1])
    mode=a.selectbox('실적 조건',GROWTH,key='scan_mode')
    market=b.selectbox('대상 시장',['전체','KOSPI','KOSDAQ'],key='scan_market')
    a,b,c=filters.columns(3)
    horizon=a.selectbox('시장 대비 수익률 > 0',[R60,R20],key='scan_rs')
    st.session_state.setdefault('scan_adx',20)
    cutoff=b.slider('ADX 최솟값',0,60,step=1,key='scan_adx')
    cap=c.slider('ATR 상한(%) · 0은 제한 없음',0.0,20.0,step=0.5,key='scan_cap')
    if market!='전체': data=data[data['시장']==market]
    with filters.expander('추가 조건 · 이익률과 추세 지속성'):
        margin=st.checkbox('영업이익률이 전분기·전년 동기보다 모두 개선',key='scan_margin')
        dual=st.checkbox('20일·60일 모두 소속 시장 수익률 상회',key='scan_dual')
        positive=st.checkbox('종목 자체의 20일 수익률도 양수',key='scan_positive')
    active=[t for t,v in [('이익률 개선',margin),('20·60일 RS 동시 우위',dual),('20일 상승',positive)] if v]
    if active:filters.caption('적용 중 · '+' · '.join(active))
    out,counts=evaluate(data,mode,horizon,cutoff,cap,dual=dual,absolute=positive,margin=margin)
    filters.button('필터 초기화',key='scan_reset',icon=':material/restart_alt:',on_click=reset_filters)
    with result_slot:
        st.write(f'**{market}**　·　{mode}　·　{horizon} > 0　·　ADX ≥ {cutoff}'+(f'　·　ATR ≤ {cap:g}%' if cap else ''))
        if active: st.caption('추가 조건　'+' · '.join(active))
        st.subheader('조건별 통과 종목')
        for col,title,v in zip(st.columns(4),['실적','시장 대비 우위','DI·ADX','최종 조건'],[counts[0],counts[2],counts[4],counts[5]]):
            col.metric(title,f'{v}개')
        note(f'대상 {len(out)}개 중 실적 단계 이후 추세 자료 보류 {counts[0]-counts[1]}개 · +DI > −DI 충족 {counts[3]}개 · 설정값은 연구용이며 매수 신호로 검증되지 않았습니다.', short=f'대상 {len(out)}개 · 추세 자료 보류 {counts[0]-counts[1]}개 · +DI > −DI 충족 {counts[3]}개')
    with st.expander('판정 기준과 데이터 범위'):
        st.caption('실적 조건은 기준일까지 공시된 같은 분기의 수치만 사용합니다. 비교에 필요한 값이 없으면 제외합니다.')
        st.write('동반 증가는 매출과 영업이익이 전년 동기와 전분기 대비 모두 증가한 경우입니다. 흑자전환은 전분기 기준입니다. 실적 조건 해제 시 미공시 종목도 포함합니다.')
        st.write('RS는 종목 수익률에서 같은 기간 코스피 또는 코스닥 수익률을 뺀 값입니다. 주가가 내려도 시장보다 덜 내리면 양수일 수 있습니다.')
        st.write('방향은 +DI와 −DI, 추세 강도는 ADX로 확인합니다. ATR은 일별 가격 변동폭을 나타내며 상한 필터는 ATR ÷ 종가 × 100을 사용합니다.')
        st.caption(f'{prices["start"]}~{day} · {label} 비수정 90거래일 고가·저가·종가 · 14일 지수평활(가중치 1/14). 거래 공백·기준가 변경 시 보류합니다. 종목분석의 수정주가 기반 수치와 다를 수 있습니다. 공시 정정과 종목별 결산기 차이가 있을 수 있습니다.')
    a,b=st.columns([2,1])
    query=a.text_input('종목명 또는 코드 · 검색 시 미충족 종목도 표시',key='scan_query').strip()
    display=b.selectbox('표시 범위',['조건 충족','전체 판정','추세 보류'],key='scan_view')
    view=out
    if query:
        view=out[out['종목명'].str.contains(query,case=False,regex=False)|out['종목코드'].str.contains(query,case=False,regex=False)]
    elif display=='조건 충족': view=out[out['판정']=='충족']
    elif display=='추세 보류': view=out[out['추세 자료']!='확인']
    view=view.sort_values([horizon,'거래대금 순위'],ascending=[False,True],na_position='last')
    note(f'표시 {len(view)}개 · {horizon} 높은 순 · 미충족은 처음 걸린 조건을 표시합니다.', short=f'표시 {len(view)}개 · {horizon} 높은 순')
    if view.empty:
        st.info('일치하는 종목이 없습니다. 전체 판정에서 제외 이유를 확인할 수 있습니다.')
        return
    view=view.copy()
    view['주의']=['🔴 과열' if v>100 else '🟠 주의' if v>50 else '' for v in view[horizon].fillna(0)]
    if (view[horizon]>100).any():
        st.warning('RS +100%p 넘는 과열 종목이 있습니다. 추격매수에 주의하세요.')
    cols=['종목명','주의','종목코드','판정',horizon,'+DI','-DI','ADX',VOL,'ATR(원)','종가(원)','공시분기',*FIN]
    view=view[cols+[k for k in view.columns if k not in cols]]
    summary=['종목명','주의','판정',horizon,'ADX',VOL,'+DI','-DI','영업이익 QoQ(%)','매출 QoQ(%)','종목코드']
    if dual:summary.insert(3,R60 if horizon==R20 else R20)
    if positive:summary.append('20일 수익률(%)')
    if margin:summary.extend(['영업이익률(%)','이익률 QoQ(%p)','이익률 YoY(%p)'])
    detailed=st.checkbox('공시일·거래대금·수익률 등 전체 열 보기',key='scan_columns')
    st.dataframe((view if detailed else view[summary]).round(2),hide_index=True,width='stretch',column_config={'종목명':st.column_config.TextColumn('종목명',pinned=True)})
    export=view.assign(추가조건=' · '.join(active) or '없음',실적조건=mode,RS기간=horizon,ADX하한=cutoff,ATR상한=cap or '제한 없음')
    st.download_button('현재 결과와 조건 CSV',export.round(4).to_csv(index=False).encode('utf-8-sig'),f'screen_{day}.csv','text/csv')
    st.subheader('한 종목 자세히 보기')
    options={f'{x["종목명"]} · {x["종목코드"]}':x for x in view.to_dict('records')}
    row=options[st.selectbox('종목',list(options),key='scan_detail')]
    st.write(f'{row["판정"]} · {row["시장"]} 거래대금 표본 · {label} 전체 순위 {row["거래대금 순위"]}위')
    st.caption(f'실적 {row["실적 자료"]} · {row["공시분기"] or "분기 미확인"} · {row["재무범위"]} · 공시일 {row["공시일"] or "미확인"} · 영업이익 전분기 {row["영업이익 전분기"]}')
    if row['공시 원문']:st.link_button('DART 분기 실적 원문 ↗',row['공시 원문'])
    if pd.notna(row['영업이익률(%)']):
        delta=lambda key:f"{row[key]:+.2f}%p" if pd.notna(row[key]) else '미확인'
        st.write(f"영업이익률 {row['영업이익률(%)']:.2f}% · 전분기 {delta('이익률 QoQ(%p)')} · 전년 동기 {delta('이익률 YoY(%p)')}")
    def pct(k):
        return f'{row[k]:+.2f}%' if pd.notna(row[k]) else '미확인'
    def op(k,status):
        return pct(k) if pd.notna(row[k]) else row[status]
    st.write(f'매출 증감률 · 전년 동기 {pct(FIN[0])} / 전분기 {pct(FIN[1])}')
    st.write(f'영업이익 · 전년 동기 {op(FIN[2],"영업이익 전년 동기")} / 전분기 {op(FIN[3],"영업이익 전분기")}')
    if row['추세 자료']!='확인':
        st.info(row['추세 자료'])
        return row['종목코드']
    n='60' if horizon==R60 else '20'
    ret=row[n+'일 수익률(%)']
    st.write(f'{n}거래일 수익률 {ret:+.2f}% · {row["시장"]} {ret-row[horizon]:+.2f}% · RS {row[horizon]:+.2f}%p')
    st.write(f'+DI {row["+DI"]:.2f} · −DI {row["-DI"]:.2f} · ADX {row["ADX"]:.2f} · ATR {row["ATR(원)"]:,.0f}원 ({row[VOL]:.2f}%)')
    st.caption(f'상대수익률 · 20일 {row[R20]:+.2f}%p / 60일 {row[R60]:+.2f}%p')
    mult=st.slider('가정할 하락 폭 · ATR 배수',0.5,4.0,2.0,0.5,key='scan_mult')
    weight=st.slider('가정할 종목 비중(%)',1,100,10,key='scan_weight')
    loss=min(100.0,mult*row[VOL])
    st.info(f'종가에서 {loss:.2f}% 하락하면 1주당 약 {row["종가(원)"]*loss/100:,.0f}원, 전체 계좌에는 −{loss*weight/100:.2f}% 영향')
    note('다른 보유 자산의 가격이 그대로인 현금 매수 가정입니다. 손실 한도나 손절 주문이 아니며 실제 손실은 더 클 수 있습니다.')
    return row['종목코드']
