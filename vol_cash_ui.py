"""Research-only comparison. This module does not change any account control."""
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st
from dashboard_notes import note
from dashboard_quality import saved
from scripts.vol_cash import inputs,run,HOLD,FIX,COMBO,MODES,MATCH,WARM

def csv(frame,label,name):
    st.download_button(label,frame.to_csv(index=False).encode('utf-8-sig'),name,
                       'text/csv',width='stretch',on_click='ignore')

def render(weights,loan):
    st.subheader('변동성에 따른 현금 비중 백테스트')
    note('연구용 · 현재 구성으로 과거의 급락과 반등을 비교합니다. 계좌 방어의 추천 현금 비중에는 반영하지 않습니다.')
    if loan:
        st.warning('이 비교는 차입과 이자를 제외한 총자산 기준입니다. 실제 순자산 손실과 다릅니다.')
    try:
        if st.session_state.get('portal_snapshot'):
            raise ValueError('기본 KRX 자료 선택 필요')
        prep=inputs(saved('kr_volstudy'),saved('krx_indices'),weights,datetime.now(ZoneInfo('Asia/Seoul')).date())
    except (ValueError,KeyError,IndexError,TypeError,AttributeError) as exc:
        st.info('백테스트 보류 · '+(str(exc) if isinstance(exc,ValueError) else '날짜와 수익률 자료 확인 필요'))
        return
    dates=prep[0]
    note(f'KRX · {dates[WARM]:%Y-%m-%d} ~ {dates[-1]:%Y-%m-%d} · 평가 {len(dates)-WARM}거래일 · 이전 60일은 지표 계산에만 사용', short=f'KRX · {dates[WARM]:%Y-%m-%d} ~ {dates[-1]:%Y-%m-%d} · 평가 {len(dates)-WARM}거래일')
    with st.container(border=True):
        focus=st.radio('자세히 볼 조절 방식',MODES,index=2,horizontal=True,key='vol_focus')
        c1,c2=st.columns(2)
        sigma=c1.selectbox('목표 일변동성(%)',[2,3,4],index=1,key='vol_sigma',
                            help='하루 수익률의 표준편차 목표입니다. 하루 최대 손실과는 다릅니다.')
        cost=c2.selectbox('매매금액당 비용(%)',[0.,.15,.30],index=1,key='vol_fee')
        summary,paths,events,info=run(prep,fee=cost/100,target=sigma/100,focus=focus)
        sel,hold,match=[summary.loc[k] for k in (focus,HOLD,MATCH)]
        n=int(events.bounce.sum()//len(summary)) if not events.empty else 0
        a,b,c=st.columns(3)
        a.metric('최대 낙폭',f'{sel.mdd:.1%}',f'{100*(sel.mdd-hold.mdd):+.1f}%p vs 보유')
        b.metric('반등 참여율',f'{sel.capture:.1%}' if n else '표본 없음')
        c.metric('반등폭 80% 미달',f'{int(sel.under)} / {n}회' if n else '표본 없음')
        st.write(f'**{focus}** · 보유 대비 누적수익률 차이 **{100*(sel.total-hold.total):+.2f}%p** · 평균 현금 **{sel.avg:.1%}**')
        st.write(f'같은 평균 현금을 고정했을 때보다 최대 낙폭이 {abs(100*(sel.mdd-match.mdd)):.2f}%p '+('작았습니다.' if sel.mdd>match.mdd else '컸습니다.' if sel.mdd<match.mdd else '차이로 같았습니다.'))
        if n:
            note(f'반등 구간 중 수익률이 0% 이하였던 경우 {int(sel.miss)}회 · 반등 참여율은 해당 구간 수익률 합계를 보유 전략의 반등 수익률 합계로 나눈 값입니다.', short=f'반등 구간 수익률 0% 이하 {int(sel.miss)}회')
    note('보유 전략이 하루 3% 이상 하락한 날부터 이후 5거래일을 묶습니다. 이 기간이 끝날 때까지 다음 급락은 따로 세지 않습니다. 급락일 종가 대비 5거래일 후 3% 이상 오르면 반등으로 셉니다.')
    report=summary.copy()
    pc=['total','mdd','avg','capture','worst','worst_gap','vol','turn']
    report[pc]=100*report[pc]
    report=report[['total','mdd','avg','capture','under','miss','big','worst','worst_gap','vol','turn']].round(2)
    report.columns=['수익률(%)','최대 낙폭(%)','평균 현금(%)','반등 참여율(%)','80% 미달(회)','반등 중 비수익(회)',
                    '하루 3% 이상 손실(일)','최악 하루(%)','최악 시가(%)','연환산 변동성(%)','누적 매매금액 비율(%)']
    report=report.rename_axis('전략').reset_index()
    st.subheader('보유 전략과 비교')
    plot=st.radio('비교 그래프',['누적 수익률','고점 대비 낙폭','시가 조절 후 현금'],horizontal=True,key='vol_chart')
    field={'누적 수익률':'nav','고점 대비 낙폭':'dd','시가 조절 후 현금':'cash'}[plot]
    chart=pd.DataFrame({k:paths[k][field] for k in [HOLD,FIX,focus,MATCH]})
    if field=='nav':
        chart=chart-1
    if field!='cash':
        chart.loc[dates[WARM-1]]=0
        chart=chart.sort_index()
    chart.index.name='거래일'
    st.line_chart((100*chart).round(3),height=275,y_label='%',color=['#87acff','#ffcf90','#67e4c3','#d4a5fe'])
    note('¹ 평균 현금 고정은 선택한 방식의 사후 평균 현금으로 매일 시가에 맞춘 비교용 기준입니다. 사전에 알 수 없는 값입니다.')
    st.dataframe(report,hide_index=True,width='stretch',column_config={'전략':st.column_config.TextColumn('전략',pinned=True)})
    with st.expander('급락일과 반등별 성과'):
        if events.empty:
            st.caption('관찰이 끝난 하락 구간이 없습니다.')
        else:
            detail=events[events.rule==focus].copy()
            detail['판정']=['반등 없음' if not r.bounce else '비수익' if r.missed else '80% 미달' if r.partial else '80% 이상' for r in detail.itertuples()]
            cols=['drop','strategy_drop','ref','actual','shortfall']
            detail[cols]*=100
            detail=detail[['day','end','판정']+cols].round(3)
            detail.columns=['급락일','5일 후','판정','보유 당일(%)','조절 당일(%)','보유 이후 5일(%)','조절 이후 5일(%)','보유 − 조절(%p)']
            st.dataframe(detail,hide_index=True,width='stretch')
            csv(detail,'급락과 반등 CSV','vol_events.csv')
    with st.expander('계산 기준과 일별 검산 자료'):
        st.write('시작 전일 종가에 입력 비중으로 보유한 주식을 한 묶음으로 봅니다. 이후 종목별 주식 수 비율은 유지합니다. 그대로 보유는 거래하지 않고, 나머지는 전일 종가까지의 지표로 다음 날 시가에 주식 묶음과 현금 간 비중을 맞춥니다. 밤사이 갭은 조정 전 보유량에 반영됩니다.')
        st.write('목표 주식 비중은 목표 일변동성을 추정 일변동성으로 나눈 값이며 초기 주식 비중이 상한입니다. 현금 30% 유지도 초기 현금이 30%를 넘으면 초기 현금 비중을 기준으로 합니다.')
        st.write('20일 방식은 주식 묶음의 일간 수익률 표준편차, 5·20일 방식은 두 표준편차 중 큰 값을 씁니다. 종목 간 동반 움직임은 묶음 수익률에 반영됩니다. 복합 방식은 5·20일 값, 60일 표준편차, 5·20일 값에 ATR14/ATR60을 곱한 값 중 최댓값을 씁니다. ATR은 종목별 실제 변동폭을 와일더 방식으로 평활한 뒤 주식 수 비율에 따라 합산합니다.')
        st.caption('종가 기준 낙폭과 일별 수익률입니다. 당일 장중 최저점은 측정하지 않습니다. 현금 이자·배당·차입·세금은 별도 계산하지 않고 매매금액에 선택 비용을 적용합니다. 현재 구성 종목을 과거에 적용하므로 생존 편향과 기간 선택의 영향이 있습니다.')
        report['목표 일변동성(%)']=sigma
        report['비용(%)']=cost
        report['사후 평균 기준']=focus
        csv(report,'전략 비교 CSV','vol_summary.csv')
        history=(info*100).round(5)
        history.columns=['전일 5일 표준편차(%)','전일 20일 표준편차(%)','전일 60일 표준편차(%)','전일 ATR14(%)','전일 ATR60(%)']
        for label,x in paths.items():
            for k,title in [('daily','수익률'),('gap','시가'),('cash','현금'),('dd','낙폭')]:
                history[label+' '+title+'(%)']=(100*x[k]).round(5)
        history.index=history.index.strftime('%Y-%m-%d')
        csv(history.rename_axis('거래일').reset_index(),'일별 비중과 성과 CSV','vol_paths.csv')
