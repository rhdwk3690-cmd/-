"""Session-scoped risk controls. Market data stays independent of the portfolio."""
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st
from dashboard_quality import saved
from scripts.defense import THEME,limits,stress,replay

def money(x):
    return f'{x:,.2f}만원'


def download(frame,label,filename):
    st.download_button(label,frame.to_csv(index=False).encode('utf-8-sig'),filename,
                       'text/csv',on_click='ignore',width='stretch')


def control(weights,names,snapshot,summary_slot,is_example):
    st.subheader('손실 한도 점검')
    a,b=st.columns(2)
    eq=a.number_input('현재 순자산(만원)',min_value=1.,value=1000.,step=100.,key='guard_equity',
                      help='현금과 주식 평가액 합계에서 신용융자 등 차입금을 차감한 금액입니다.')
    peak=b.number_input('순자산 고점(만원) · 모르면 0',min_value=0.,step=100.,key='guard_peak',
                        help='입출금을 조정하여 현재와 비교할 수 있는 고점만 입력하세요.')
    a,b,c=st.columns(3)
    loan=a.number_input('차입 잔액(만원)',min_value=0.,step=100.,key='guard_loan')
    daily=b.number_input('하루 손실 경고선(%)',min_value=.1,max_value=100.,value=3.,step=.5,key='guard_daily')
    dd=c.number_input('고점 대비 경고선(%)',min_value=.1,max_value=100.,value=15.,step=1.,key='guard_dd')
    limit=limits(eq,peak,daily,dd)
    cap=limit['budget']
    st.caption('금액은 만원 단위입니다. 하루 경고선과 고점 대비 경고선 중 먼저 닿는 금액을 적용합니다. 초기 금액과 경고선은 계산 예시입니다.')
    if not peak:
        st.caption('고점 미입력 · 하루 손실 경고선만 적용 중')
    elif limit['remaining']<=0:
        st.error(f"현재 고점 대비 {limit['drawdown']:.2f}% · 고점 대비 경고선에 이미 도달했습니다.")
    else:
        st.write(f"현재 고점 대비 **{limit['drawdown']:.2f}%**　·　고점 대비 경고선까지 **{money(limit['remaining'])}**")
    if loan:
        st.warning('차입 잔액을 고정하고 계산합니다. 이자·반대매매·담보 부족 여부는 계산하지 않습니다.')
    stocks=[t for t in weights if t!='CASH']
    groups={t:THEME.get(t[:6],'미분류') if t.endswith(('.KS','.KQ')) else '미분류' for t in stocks}
    semi=[t for t in stocks if groups[t]=='반도체']
    with st.container(border=True):
        st.subheader('갭 하락과 장중 추가 하락')
        chosen=st.multiselect('별도 시가 하락률을 적용할 종목',stocks,default=semi,
                              format_func=lambda t:names[t],key='guard_focus')
        st.caption('처음에는 관심 업종의 반도체 대표주만 선택합니다. 연관 종목을 직접 추가하거나 선택을 해제할 수 있습니다.')
        a,b,c=st.columns(3)
        gap=a.slider('그 외 주식 시가 하락(%)',0,40,3,key='guard_gap')
        sector=b.slider('선택 종목 시가 하락(%)',0,40,7,key='guard_semi',disabled=not chosen)
        session=c.slider('시가 이후 전체 추가 하락(%)',0,40,2,key='guard_session')
        sim=stress(weights,chosen,eq,loan,gap,sector,session,cap)
        focus=sum(weights[t] for t in chosen)
        st.caption(f"총자산 {money(eq+loan)} · 현금 {weights.get('CASH',0):.1%} · 선택 종목 {focus:.1%} · 순자산 대비 주식 노출 {sim['exposure']:.1%}")
        left=sim['left']
        if sim['net']<=0:
            st.error('가정한 하락으로 순자산이 0 이하가 됩니다.')
        elif cap==0:
            st.error('고점 기준으로 남은 손실 여력이 없습니다.')
        elif sim['opening']>=cap-1e-9:
            st.warning('가정한 시가에서 이미 경고선에 도달합니다. 장중 대응 전에 발생하는 손실입니다.')
        elif left<=1e-9:
            st.warning('시가 이후 추가 하락 단계에서 경고선에 도달합니다.')
        else:
            st.info('이 가정에서는 경고선에 닿지 않습니다. 실제 손실은 더 클 수 있습니다.')
        a,b,c=st.columns(3)
        a.metric('경고선까지 허용 손실',money(cap))
        b.metric('시가 손실',money(sim['opening']))
        c.metric('추가 하락 포함 손실',money(sim['loss']))
        status='경고선 초과액' if left<0 else '남은 여력'
        st.write(f"**{status} {money(abs(left))}**　·　하락 후 순자산 {money(sim['net'])} ({-sim['loss']/eq:.2%})")
        st.caption(f"장중 추가 손실 {money(sim['extra'])} · 시가 하락 후 남은 주식 평가액에 추가 하락률을 적용합니다. 현금은 그대로 유지합니다.")
    worst=None
    if snapshot:
        opening,_=paths(snapshot,weights)
        worst=(str(opening.idxmin().date()),max(0.,-opening.min()*(eq+loan)))
        if (datetime.now(ZoneInfo('Asia/Seoul')).date()-opening.index[-1].date()).days>4:
            st.warning('KRX 기준일이 4일 넘게 지났습니다. 과거 자료는 현금 비중 계산에서 제외했습니다.')
            worst=None
    from terminal_ui import strip
    target=cash_panel(weights,eq+loan,sim['loss'],cap,worst) if stocks else None
    gap_active=bool(stocks and worst and st.session_state.get('guard_use_gap'))
    evaluated=max(sim['loss'],worst[1]) if gap_active else sim['loss']
    title='예시 계좌 · 종목과 금액을 수정하세요' if is_example else '입력 계좌 · 수동 계산'
    title+=' · 과거 갭 포함' if gap_active else ''
    title+=' / '+('경고선 도달' if evaluated>=cap-1e-9 else '가정 손실 한도 이내')
    summary_slot.html(strip([('가정 손실',money(evaluated)),('허용 손실',money(cap)),
                             ('현재 현금',f"{weights.get('CASH',0):.1%}"),
                             ('시나리오 기준 현금',f'{target:.1%}' if target is not None else '보류')],
                            title,'alert' if evaluated>=cap-1e-9 else 'ready'))
    if sim['rows']:
        top=sim['rows'][0]
        st.subheader('종목별 손실 기여도')
        if sim['loss']>0:
            st.write(f"가장 큰 손실 기여 종목은 **{names[top['ticker']]}** · {money(top['loss'])} ({top['loss']/sim['loss']:.1%})")
        table=[]
        for r in sim['rows']:
            t=r['ticker']
            table.append({'종목':names[t],'티커':t,'관심 업종':groups[t],'총자산 비중(%)':100*r['weight'],
                '시가 하락 가정(%)':sector if t in chosen else gap,'추가 하락 가정(%)':session,
                '시가 손실(만원)':r['opening'],'추가 손실(만원)':r['extra'],
                '합계 손실(만원)':r['loss'],'순자산 영향(%p)':-100*r['loss']/eq})
        frame=pd.DataFrame(table).round(4)
        st.dataframe(frame,hide_index=True,width='stretch')
        download(frame,'종목별 손실 시나리오 CSV','account_stress.csv')
    if semi:
        share=sum(weights[t] for t in semi)
        st.write(f'**반도체 대표주**　총자산 {share:.1%} · 순자산 대비 {share*(eq+loan)/eq:.1%}')
        sector_context()
    return eq,loan,dd,cap


def sector_context():
    from scripts.sector_metrics import load_series,compare
    try:
        if st.session_state.get('portal_snapshot'):
            raise ValueError()
        calendar=saved('krx_indices')
        today=datetime.now(ZoneInfo('Asia/Seoul')).date()
        series=load_series(saved('kr_themes'),'BASKET',calendar,today)
        if max(series)!=max(calendar) or (today-datetime.fromisoformat(max(series)).date()).days>4:
            raise ValueError()
        row=next(x for x in compare(series,5)['rows'] if x['업종']=='반도체')
        st.caption(f"KRX {max(series)} · 반도체 표본 전체의 최근 5거래일 거래대금 비중 변화 {row['비중 변화(%p)']:+.2f}%p · 일평균 {row['일평균 증감(억원)']:+,.0f}억원. 순매수와 급락 예측에는 쓰지 않습니다.")
    except (ValueError,KeyError,StopIteration,TypeError,ArithmeticError):
        st.caption('반도체 거래대금 비교 보류 · 기준일이나 표본 확인 필요')


def cash_panel(weights,gross,loss,cap,worst):
    from scripts.defense import cash_floor
    cash=weights.get('CASH',0.)
    with st.container(border=True,key='guard_cash_box'):
        st.subheader('추천 현금 비중')
        if worst:
            day,gap=worst
            st.caption(f'현재 비중으로 다시 계산한 과거 최대 시가 손실 {money(gap)} · {day}')
            strict=st.toggle('과거 최대 갭 하락도 함께 적용',value=False,key='guard_use_gap')
            if strict:
                loss=max(loss,gap)
                st.caption('입력한 시나리오와 과거 시가 손실 중 더 큰 값 하나를 적용합니다.')
        else:
            st.caption('비교 가능한 과거 갭 하락 자료가 없어 입력 시나리오만 반영합니다.')
        plan=cash_floor(gross,cash,loss,cap)
        if not plan:
            st.info('고점 경고선에 이미 도달해 추가 손실 여력이 없습니다. 현금 비중 추천을 보류합니다.' if not cap else
                    '가정한 손실이 0원이라 현금 비중 추천을 보류합니다.')
            return
        target=plan['target']
        extra=plan['extra']
        a,b,c=st.columns(3)
        a.metric('현재 현금',f'{cash:.1%}')
        b.metric('시나리오 기준 추천',f'{target:.1%}')
        c.metric('추가 현금 환산액',money(extra))
        st.caption('경고선을 지키기 위한 가정별 계산입니다. 실제 손실은 한도를 넘을 수 있습니다.')
        if extra>1e-8:
            st.write(f"현금 **+{(target-cash)*100:.1f}%p** 가정 시 손실 **{money(loss)} → {money(plan['after'])}**")
        else:
            st.write(f"현금 비중 유지 시 가정 손실 **{money(loss)}** · 설정한 한도 이내")
        st.caption(f"총자산 기준 · 한도 충족에 필요한 최소 현금 {plan['floor']:.1%} · 추천 비중은 현재 현금보다 낮추지 않습니다.")
        with st.expander('현금 비중별 손실 비교와 계산식'):
            st.write('주식별 비율을 유지하며 주식 일부를 현금으로 바꾸고, 차입금과 총자산은 고정합니다. 필요한 최소 현금 비중은 1 − 현재 주식 비중 × 허용 손실 ÷ 가정 손실입니다. 0% 이상으로 제한하고 0.1%p 단위로 올립니다.')
            st.caption('입력한 가정의 손실 한도만 반영합니다. 세금·거래비용·체결 지연과 더 큰 급락은 반영하지 않아 실제 손실을 보장하지 않습니다. 차입이 있으면 담보 조건은 별도 확인이 필요합니다.')
            levels=sorted({round(x,8) for x in [cash,target,.25,.5,.75,1] if x>=cash})
            cases=[]
            for x in levels:
                adjusted=loss*(1-x)/(1-cash)
                cases.append({'현금(%)':100*x,'추가 현금(만원)':gross*(x-cash),
                              '가정 손실(만원)':adjusted,'한도 잔여(만원)':cap-adjusted})
            frame=pd.DataFrame(cases).round(4)
            st.dataframe(frame,hide_index=True,width='stretch')
            download(frame,'현금 비중별 비교 CSV','cash_scenarios.csv')
        return target


def history(weights):
    if st.session_state.get('portal_snapshot'):
        raise ValueError('기본 KRX 자료로 돌아오면 과거 비교가 가능합니다.')
    calendar=saved('krx_indices')
    today=datetime.now(ZoneInfo('Asia/Seoul')).date()
    first,pairs=replay(saved('kr_defense'),calendar,weights,today)
    dates=pd.to_datetime([d for d,_ in pairs])
    frames=[pd.DataFrame([{t:v[i] for t,v in q.items()} for _,q in pairs],index=dates) for i in (0,1)]
    return first,frames,calendar


def historical_prices(snapshot,benchmark):
    first,(opening,returns),calendar=snapshot
    levels=(1+returns).cumprod()
    levels.loc[pd.Timestamp(first)]=1.
    levels=levels.sort_index()
    market={'^KS11':'KOSPI','^KQ11':'KOSDAQ'}[benchmark]
    levels[benchmark]=[calendar[t.date().isoformat()][market][0] for t in levels.index]
    return levels


def paths(snapshot,weights):
    first,(opening,returns),calendar=snapshot
    w=pd.Series(weights).reindex(returns.columns)
    return opening.dot(w),returns.dot(w)


def gap_table(snapshot,weights,eq,loan,cap):
    opening,close=paths(snapshot,weights)
    exposure=(eq+loan)/eq
    daily=pd.DataFrame({'시가(%)':100*exposure*opening,'장중 기여(%p)':100*exposure*(close-opening),
                        '종가(%)':100*exposure*close,'시가 손익(만원)':(eq+loan)*opening,
                        '종가 손익(만원)':(eq+loan)*close})
    daily.index.name='거래일'
    daily.index=daily.index.strftime('%Y-%m-%d')
    daily=daily.sort_values('시가(%)')
    st.subheader('갭 하락과 장중 변동 기록')
    st.caption(f"KRX {min(daily.index)} ~ {max(daily.index)} · 최근 공통 {len(daily)}거래일 · 해당 일 전일 종가에 현재 비중과 차입금을 적용한 가상 손익")
    if len(daily)<len(saved('kr_defense')['history']):
        st.caption('거래 공백·신규 상장·기준가 변경 등으로 모든 종목이 연속된 구간만 사용했습니다.')
    if cap:
        early=daily['시가 손익(만원)']<=-cap+1e-9
        late=daily['종가 손익(만원)']<=-cap+1e-9
        st.write(f"시가부터 한도 도달 **{early.sum()}일** · 그중 종가에 한도 안으로 회복 **{(early & ~late).sum()}일** · 시가는 한도 이내였으나 종가에 도달 **{(~early & late).sum()}일**")
    st.caption('시가와 종가는 전일 종가 기준입니다. 장중 기여는 두 수익률의 차이이며 장중 최저가나 경보 발생 시점은 알 수 없습니다.')
    st.dataframe(daily.head(5).round(2).reset_index(),hide_index=True,width='stretch')
    download(daily.round(5).reset_index(),'시가·장중·종가 전체 CSV','account_gap_history.csv')
