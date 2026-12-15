"""Read-only strategy comparison. Each line includes a common pre-trade origin."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dashboard_notes import note
from dashboard_quality import saved


def download(frame,label,name):
    st.download_button(label,frame.to_csv(index=False).encode('utf-8-sig'),name+'.csv',
                       'text/csv',key='bt_csv_'+name,on_click='ignore')


def render():
    data=saved('strategy_bt')
    if not data:
        st.info('검증을 마친 모의매매 기록이 아직 없습니다.')
        return
    days=data['days']
    cases=data['portfolios']
    bench=data['benchmarks']
    st.caption(f"모의투자  {days[1]} ~ {days[-1]}   ·   {len(days)-1}거래일   ·   매일 TOP200 재선정   ·   총 {data['universe']:,}종목")
    note('매출과 영업이익이 전년 동기·전분기보다 늘고, 60일 상대수익률이 양수이며 +DI가 −DI보다 높고 ADX가 20 이상인 종목을 추적했습니다.')
    if all(item['ret']<0 for item in cases.values()):
        st.warning('모든 조건에서 손실이 났습니다. 주식 비중이 낮으면 하락장에서 손실이 줄어들 수 있으므로 수익률과 평균 주식 비중을 함께 보세요.')
    chosen=st.selectbox('비교할 매매 조건',list(cases),key='bt_case')
    r=cases[chosen]
    left,right,third,fourth=st.columns(4)
    left.metric('누적 수익률',f"{r['ret']:+.2f}%")
    right.metric('최대낙폭',f"{r['mdd']:.2f}%")
    third.metric('ATR 손절',f"{r['stops']}건")
    fourth.metric('반복 손절',f"{r['repeats']}건")
    st.caption(f"총 {r['count']}건 중 손실 {r['losses']}건  ·  손절 후 10거래일 안에 재진입 {r['reentries']}건  ·  평균 주식 비중 {r['exposure']:.1f}%")
    note('반복 손절은 같은 종목을 손절 후 10거래일 이내에 다시 사고, 그 거래도 ATR 손절로 끝난 경우입니다. 추세 이탈 손실은 별도로 집계합니다.')
    view=st.radio('곡선 선택',['누적 수익률','고점 대비 낙폭'],horizontal=True,key='bt_view',label_visibility='collapsed')
    fig=go.Figure()
    daily=pd.DataFrame({'날짜':days})
    lines={chosen:r}
    if chosen!='기본': lines['기본']=cases['기본']
    lines.update(bench)
    for name,item in lines.items():
        returns=[round(100*(v/item['nav'][0]-1),3) for v in item['nav']]
        daily[name+' 수익률(%)']=returns
        daily[name+' 낙폭(%)']=item['dd']
        color={'KOSPI':'#D99120','KOSDAQ':'#9884D9','기본':'#76879A'}.get(name)
        fig.add_trace(go.Scatter(x=days,y=returns if view=='누적 수익률' else item['dd'],name=name,
                      mode='lines',line=dict(color='#0BABA1' if name==chosen else color,width=3 if name==chosen else 1.7),
                      hovertemplate='%{y:.2f}%<extra>%{fullData.name}</extra>'))
    fig.update_layout(height=340,margin=dict(l=8,r=12,t=10,b=10),hovermode='x unified',
                      legend=dict(orientation='h',y=-.16),yaxis_ticksuffix='%')
    st.plotly_chart(fig,use_container_width=True,config={'displayModeBar':False})
    note(f"지수는 {days[0]} 종가 기준 가격수익률입니다. 매매 전략은 현금을 보유할 수 있어 지수와 투자 비중이 다릅니다.", short=f'지수 기준일 {days[0]}')
    download(daily,'일별 수익률·낙폭 CSV','top200_equity')
    st.subheader('조건별 성과')
    summary=pd.DataFrame([{'조건':n,'수익률(%)':v['ret'],'최대낙폭(%)':v['mdd'],
                           '주식 비중(%)':v.get('exposure',100),'거래':v.get('count'),
                           '손실':v.get('losses'),'승률(%)':v.get('win'),'손절':v.get('stops'),
                           '재진입':v.get('reentries'),'반복 손절':v.get('repeats')}
                          for n,v in {**cases,**bench}.items()])
    st.dataframe(summary,hide_index=True,use_container_width=True)
    note('각 행은 기본 전략에서 한 가지 조건만 바꿨습니다. ATR 손절 제외도 추세가 꺾이면 매도합니다. 비용 2배는 매수·매도 각각 0.30%입니다.')
    download(summary,'성과 비교 CSV','top200_comparison')
    with st.expander('월별 수익률과 매도 사유별 손익'):
        monthly=[]
        start=0
        for i in range(1,len(days)):
            if i==len(days)-1 or days[i+1][:7]!=days[i][:7]:
                row={'기간':days[start+1]+' ~ '+days[i]}
                for name,item in lines.items():
                    row[name+'(%)']=round((item['nav'][i]/item['nav'][start]-1)*100,2)
                monthly.append(row)
                start=i
        note('직전 월말 평가액 대비 수익률입니다. 첫 달과 마지막 달은 검증 기간에 포함된 거래일만 계산했습니다.')
        st.dataframe(pd.DataFrame(monthly),hide_index=True,use_container_width=True)
        grouped=pd.DataFrame(r['trades']).groupby('reason').agg(
            거래=('code','size'),손실=('pnl',lambda x:int((x<0).sum())),순손익=('pnl','sum')).reset_index()
        st.dataframe(grouped.rename(columns={'reason':'매도 사유','순손익':'순손익(원)'}),hide_index=True,use_container_width=True)
        note('순손익은 매수와 매도 비용을 차감한 모의투자 금액입니다.')
    st.subheader('매매 기록')
    log=pd.DataFrame(r['trades']).rename(columns={'code':'종목코드','name':'종목명','signal':'신호일','entry':'매수일','exit':'매도일',
        'days':'보유 거래일','buy':'매수가','sell':'매도가','reason':'종료 사유','pnl':'순손익(원)','ret':'수익률(%)',
        'reentry':'재진입','repeat':'반복 손절','filing':'비교 자료 최종 접수일','period':'실적 분기','adjusted':'기준가 보정'})
    subset=st.radio('거래 필터',['전체','손실','반복 손절'],horizontal=True,key='bt_subset')
    if subset=='손실': log=log[log['순손익(원)']<0]
    if subset=='반복 손절': log=log[log['반복 손절']]
    query=st.text_input('종목명 또는 코드',key='bt_search').strip()
    if query:
        log=log[(log['종목명']+log['종목코드']).str.contains(query,regex=False,case=False)]
    st.caption(f'{chosen} · {len(log)}건')
    if len(log):
        st.dataframe(log.sort_values('매도일',ascending=False),hide_index=True,use_container_width=True)
        download(log,'조회한 매매 기록 CSV','top200_trades')
    else:
        st.info('조건에 맞는 기록이 없습니다.')
    with st.expander('매매 규칙과 데이터 검증'):
        st.markdown("""
- **진입**  KRX 유가증권·코스닥 거래대금 상위 200종목에서 신호가 나온 다음 날 시가에 60일 상대수익률 순으로 진입합니다. 전일 대비 시가가 29.5% 이상 오른 종목과 기준가 변경 종목은 건너뜁니다.
- **비중**  초기 1억 원, 최대 10종목, 전일 자산의 10% 이내에서 정수 주식으로 매수합니다. 현금 이자는 없고 매매 비용은 기본 편도 0.15%로 가정했습니다.
- **청산**  +DI ≤ −DI 또는 60일 상대수익률 ≤ 0이면 다음 시가에 팝니다. 기본 손절선은 매수가에서 신호일 ATR의 2배를 뺀 값입니다. 장중에는 손절선, 그 아래로 시작하면 시가로 처리합니다. 남은 주식은 마지막 종가에 청산합니다.
- **재진입**  기본은 손절 다음 거래일부터 가능하고, 5일 대기는 여섯 번째 거래일부터 가능합니다. 추세 이탈 매도에는 대기 규칙이 없습니다.
- **자료**  KRX 시세 90일로 지표를 계산합니다. OpenDART 전년 동기는 당기 보고서의 비교 금액을 사용합니다. 비교 분기의 마지막 접수일 다음 거래일부터 사용하고 4분기는 연간에서 9개월 누적을 뺍니다. 실적을 비교할 수 없는 종목은 실적 조건을 적용할 때 제외합니다. 8월 18일부터 2분기, 11월 17일부터 3분기 이상을 요구했습니다. 보유 중 시세 공백은 마지막 종가로 평가하고, 지표 산출이 중단되면 추세 매도를 유보합니다.
""")
        st.write(f"선택 조건에서 보유 중 거래 공백 {r['gaps']}종목·일, 기준가 비율로 수량과 손절선 보정 {r['adjustments']}건, 기준가 변경 또는 급등으로 진입 제외 {r['skipped']}건입니다.")
        audit=pd.DataFrame(data['audit'],columns=['신호일','기술지표 산출','추세 충족','추세 충족 중 실적 비교 가능','두 조건 충족'])
        st.write(f"마지막 날 전체 재무제표와 주요 계정 자료 양쪽에서 비교 가능한 {data['checked']}종목 중 {data['matched']}종목의 실적 통과 여부가 일치했습니다.")
        st.caption('일별 검증은 다중회사 주요 계정을 사용합니다. 종목 발굴 화면은 단일회사 전체 재무제표를 사용하므로 자료 범위에 따라 통과 종목 수가 달라질 수 있습니다.')
        st.dataframe(audit,hide_index=True,use_container_width=True)
        download(audit,'일별 검증 현황 CSV','top200_coverage')
    st.caption('한 구간의 모의투자입니다. 현재 조회한 공시의 정정 이력과 기업 코드 변경, 거래 정지, 배당, 호가·체결 제약을 완전히 복원할 수 없습니다. 실전 수익을 보장하지 않습니다.')
