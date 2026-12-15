"""Read-only KRX checklist, separate from risk scores and cash weights."""
from datetime import datetime
from zoneinfo import ZoneInfo
import streamlit as st
from dashboard_notes import note
import pandas as pd
from dashboard_quality import saved
from scripts.downturn import inspect
from rotation_ui import snapshot, NAMES


def describe(x):
    part=x['part']
    old=x['old']
    position='아래' if x['gap']<0 else '위' if x['gap']>0 else '일치'
    trend=f"200일선 {position} {x['gap']:+.1f}%"
    if not part:
        divergence='종목별 시세 대기'
    elif x['divergence']:
        divergence='신고가 속 참여 약화' if x['high'] else '지수 상승 속 참여 약화'
    else:
        divergence='괴리 조건 미충족'
    if old:
        rotation=f"기존 주도주 {old['lag']}/{old['valid']}개 지수 하회 · 새 후보 {old['new']}개"
    else:
        rotation='주도주 찾기 자료 대기'
    rebound='자료 대기' if not part else '조건 충족' if x['rebound'] else '조건 미충족'
    volume='투매 조건 충족' if x['panic'] else '투매 조건 미충족'
    info=(f"50일선 위 {part['now']:.1f}% ({part['change']:+.1f}%p) · {part['valid']:,}개 비교"
          if part else '50일선 위 종목 비율 확인 대기')
    rows=[
        ('장기 추세',trend,f"200일선 {x['ma200']:,.2f}"),
        ('지수와 시장 폭',divergence,f"60일 종가 신고가 {'해당' if x['high'] else '아님'} · 지수 5일 {x['week']:+.2f}%"),
        ('상승 참여',info,f"ADR20 {x['adr']:.1f}% ({x['delta']:+.1f}%p)"),
        ('주도주',rotation,'기존 주도주 과반 약세' if old and old['lag']*2>old['valid'] else '과반 약세 아님' if old else '미확인'),
        ('매도 강도',volume,f"하루 {x['move']:+.2f}% · 하락 종목 {x['falling']:.1f}% · 거래량 {x['volume']:.2f}배"),
        ('반등 확인',rebound,f"20일선 {'위' if x['above20'] else '이하'} · 최근 20일 유효 FTD {'있음' if x['recent'] else '없음'}")
    ]
    return rows


def render(audits):
    if st.session_state.get('portal_snapshot'):return
    rank=saved('kr_flow')
    day=rank.get('date')
    bundle=saved('krx_indices'),saved('pulse_breadth')
    tech=saved('kr_top_technicals')
    rotation,_=snapshot()
    today=datetime.now(ZoneInfo('Asia/Seoul')).date()
    st.subheader('하락 전환 점검',anchor=False)
    note(f'KRX {day or "확인 대기"} 종가 · 5거래일 전과 비교 · 현금 비중과 위험 점수에는 반영하지 않습니다.', short=f'KRX {day or "확인 대기"} 종가 · 5거래일 전 대비')
    cards=[]
    details=[]
    for market,name in NAMES.items():
        try:
            if rank.get('status')!='verified' or rank.get('date_quality')!='official_requested_date':
                raise ValueError('KRX 거래일 대기')
            x=inspect(market,*bundle,audits.get(market,{}),day,today,tech,rotation)
            rows=describe(x)
        except (KeyError,ValueError,TypeError,IndexError,AttributeError,ArithmeticError):
            cards.append(f'<section class="watch"><strong>{name} · 판정 보류</strong><div>지수·시장 폭·검산 기준일 확인 대기</div></section>')
            continue
        details.extend(dict(기준일=day,시장=name,항목=k,결과=v,근거=w) for k,v,w in rows)
        tone='shock' if x['panic'] else 'check' if x['gap']<0 or x['divergence'] else 'observe'
        headline=rows[0][1]
        summary=rows[1][1] if x['divergence'] else rows[2][1]
        cards.append(f'<section class="watch {tone} downturn"><strong>{name}　<b>{headline}</b></strong>'
                     f'<div>{summary}</div><div>{rows[3][1]}</div>'
                     f'<div>{rows[4][1]} · 반등 {rows[5][1]}</div></section>')
    st.html('<div class="desk-pair">'+''.join(cards)+'</div>')
    if not details:return
    with st.expander('하락 전환 근거와 대응 원칙'):
        st.markdown('**지수와 종목이 함께 움직이는지 먼저 확인하세요.**')
        for name in NAMES.values():
            group=[r for r in details if r['시장']==name]
            if group:
                st.markdown('**'+name+'**')
                for r in group:
                    st.write(f"{r['항목']}　{r['결과']} · {r['근거']}")
        st.markdown('**약세장에서 점검할 세 가지**')
        st.write('① 200일선 아래라면 현금 여력과 감당할 손실부터 확인합니다. 방어주도 주식 노출에 포함합니다.')
        st.write('② 기존 주도주의 지수 대비 수익률과 이탈 여부를 확인합니다. 실적 기대나 저평가를 이유로 정한 손실 한도를 바꾸지 않습니다.')
        st.write('③ 투매를 바닥으로 단정하지 않습니다. 시장 참여가 회복되는지, 새 주도주 후보가 지수보다 강한지 확인합니다.')
        st.caption('지수와 시장 폭의 괴리 · 60거래일 종가 신고가 또는 5일 상승 중 ADR20과 50일선 위 종목 비율이 모두 하락한 경우입니다. 55거래일 연속 거래되고 기준가가 이어진 동일 종목만 비교합니다. 당일 집계 종목의 70% 또는 350개 미만이면 보류합니다.')
        st.caption('주도주 · 각 시장 거래대금 상위 100개 중 20일 수익률 상위 20개를 봅니다. 5일 전 주도주와 비교합니다. 새로 진입해 지수를 이기고 수익률이 양수이며 거래대금이 증가한 종목을 후보로 표시합니다.')
        st.caption('투매 · 하루 3% 이상 하락, 하락 종목 80% 이상, 직전 20일 평균 대비 거래량 1.5배 이상을 모두 충족해야 합니다. 반등 · 20일선 상회, 최근 20거래일 유효 FTD, ADR20과 50일선 위 종목 비율 동반 상승을 확인합니다. 연구용 기준으로 매매 신호나 바닥 확정을 뜻하지 않습니다.')
        if rotation:
            for market,name in NAMES.items():
                if st.button(name+' 기존 주도주와 새 후보 보기',key='turn_'+market,width='stretch'):
                    st.session_state.update(rotation_market=market,rotation_filter='전체',rotation_query='',miner_signal_view='주도주 찾기')
                    st.rerun()
        st.download_button('하락 전환 점검 CSV',pd.DataFrame(details).to_csv(index=False).encode('utf-8-sig'),
                           f'downturn_{day}.csv','text/csv',on_click='ignore')
