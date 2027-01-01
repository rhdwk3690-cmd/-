"""Turnover dashboard with separate universes, dates and basket constituents."""
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dashboard_notes import note
from dashboard_quality import saved
from scripts.sector_metrics import BASKETS,MODES,compare,load_series,members,EOK

MINT='#66e0ca'
GOLD='#f5bc70'
BLUE='#82b3f7'


def load(mode):
    data=saved('kr_themes' if mode=='BASKET' else 'kr_sectors')
    calendar=saved('krx_indices')
    if st.session_state.get('portal_snapshot'):
        raise ValueError('기본 KRX 자료를 선택하면 업종 비교를 볼 수 있습니다.')
    today=datetime.now(ZoneInfo('Asia/Seoul')).date()
    series=load_series(data,mode,calendar,today)
    return data,series,max(calendar)


def buttons():
    for col,mode,title in zip(st.columns(2),('BASKET','KRX'),('관심 업종 순환매','KRX 업종별 거래대금')):
        try:
            data,series,anchor=load(mode)
            result=compare(series,5)
            gains=sum(r['구분']=='금액·비중 증가' for r in result['rows'])
            info=f"{data['date'][5:]} 기준 · 5일 금액·비중 동반 증가 {gains}/{len(result['rows'])}개"
            if data['date']!=anchor:
                info+=' · 이전 자료'
        except (ValueError,KeyError,TypeError,IndexError,AttributeError,ArithmeticError):
            info='자료 확인 대기'
        if col.button(f'**{title}　↗**  \n{info}',key='miner_card_sector_'+mode,width='stretch'):
            st.session_state['sector_mode']=mode
            st.session_state['miner_signal_view']='업종별 순환매'
            st.rerun()


def export(df,caption,tag,mode,n,stats):
    out=df.copy()
    for key,field in [('after','현재'),('before','이전')]:
        days=stats[key]
        out.insert(0,field+' 기간',days[0]+' ~ '+days[-1])
    out.insert(0,'분류',MODES[mode])
    st.download_button(caption,out.to_csv(index=False).encode('utf-8-sig'),
                       f"sector_{tag}_{mode}_{stats['after'][-1]}_{n}d.csv",'text/csv',
                       on_click='ignore',width='stretch',key='sector_csv_'+tag)


def plot_changes(rows,col):
    ordered=sorted(rows,key=lambda r:r[col])
    changes=[r[col] for r in ordered]
    names=[r['업종'].removeprefix('KRX ') for r in ordered]
    colors=[MINT if r['구분']=='금액·비중 증가' else GOLD if r['구분']=='금액·비중 감소' else BLUE for r in ordered]
    share=col=='비중 변화(%p)'
    scale=max(max(map(abs,changes)),.001)
    chart=go.Figure(go.Bar(x=changes,y=names,orientation='h',marker_color=colors,
        text=[f'{x:+.2f}' if share else f'{x:+,.0f}' for x in changes],
        textposition='outside',textfont=dict(color='#ecf4ff',size=11),cliponaxis=False,
        customdata=[(r['구분'],r['비중 변화(%p)'],r['일평균 증감(억원)']) for r in ordered],
        hovertemplate='%{y} · %{customdata[0]}<br>비중 %{customdata[1]:+.3f}%p<br>일평균 %{customdata[2]:+,.1f}억원<extra></extra>'))
    chart.update_layout(height=31*len(rows)+45,margin=dict(l=5,r=6,b=30,t=8),bargap=.36,
        yaxis=dict(automargin=True,tickfont=dict(size=11),fixedrange=True),
        xaxis=dict(range=[min(0,min(changes))-.32*scale,max(0,max(changes))+.32*scale],
                   zeroline=True,zerolinecolor='#9baec3',showticklabels=False,showgrid=False,fixedrange=True),
        paper_bgcolor='rgba(0,0,0,0)',plot_bgcolor='rgba(0,0,0,0)',font_color='#dce8fa')
    st.plotly_chart(chart,theme=None,width='stretch',config={'displayModeBar':False})


def body(mode,n):
    data,series,anchor=load(mode)
    stats=compare(series,n)
    rows=stats['rows']
    old,now=stats['before'],stats['after']
    st.caption(f"현재 {now[0]} ~ {now[-1]}　·　직전 {old[0]} ~ {old[-1]}")
    if data['date']<anchor:
        st.info(f"업종지수 집계는 {data['date']}까지입니다. 시장 지수 최신일({anchor})과 다릅니다." if mode!='BASKET'
                else f"종목 집계는 {data['date']}까지입니다. 시장 지수 최신일({anchor})과 다릅니다.")
    if (datetime.now(ZoneInfo('Asia/Seoul')).date()-datetime.fromisoformat(data['date']).date()).days>5:
        st.warning('기준일이 5일 넘게 지났습니다. 아래는 과거 자료입니다.')
    if mode=='BASKET':
        note('KRX 종목별 거래대금 · 직접 구성한 15개 관심 업종, 90종목 고정 표본 · 분모는 코스피·코스닥 전체 거래대금')
    elif mode=='KRX':
        note('KRX 업종지수 17개 · 코스피와 코스닥 지수 거래대금 합계 대비 · 지수 간 종목이 겹칠 수 있어 비중을 합산하지 않습니다.')
    else:
        note(f"{MODES[mode]}지수 21개 · 해당 시장 지수 거래대금 대비 · 제조 등 중복 상위·하위 분류 제외")
    with st.container(border=True):
        c1,c2,c3=st.columns(3)
        c1.metric('시장 일평균',f"{stats['now']/10000:,.2f}조원",f"{stats['change']:+.1f}%")
        c2.metric('금액·비중 동반 증가',f"{sum(r['구분']=='금액·비중 증가' for r in rows)} / {len(rows)}")
        c3.metric('비중만 증가',f"{sum(r['구분']=='비중만 증가' for r in rows)}개")
        note(f"직전 시장 일평균 {stats['prev']/10000:,.2f}조원 · 거래대금은 매수와 매도가 체결된 금액입니다. 순매수나 업종 사이의 자금 이동은 확인할 수 없습니다.", short=f"직전 시장 일평균 {stats['prev']/10000:,.2f}조원")
    if mode=='BASKET' and len(rows)<len(BASKETS):
        st.warning('두 기간 중 거래 자료가 빠져 제외한 업종 · '+', '.join(sorted(set(BASKETS)-{r['업종'] for r in rows})))
    prices=data.get('prices') or {}
    dates=sorted(series)
    if mode!='BASKET' and prices.get('dates')==[dates[-1],dates[-6],dates[-21]]:
        end,week,month=(prices['closes'][d][mode] for d in prices['dates'])
        leaders=pd.DataFrame([{
            '업종':r['업종'],
            '5일(%)':100*(end[r['업종']]/week[r['업종']]-1),
            '20일(%)':100*(end[r['업종']]/month[r['업종']]-1),
            '비중 변화(%p)':r['비중 변화(%p)'],
            '거래대금 증감률(%)':r['거래대금 증감률(%)']
        } for r in rows]).sort_values('5일(%)',ascending=False)
        st.subheader('업종 지수 수익률과 거래대금')
        st.caption(f"{dates[-1]} 종가 기준 · 5·20거래일 수익률 · 거래대금은 최근 {n}거래일과 직전 {n}거래일 비교")
        st.dataframe(leaders.round(2),hide_index=True,width='stretch',height=260)
    st.subheader('업종별 증감')
    field=st.radio('비교 기준',['비중 변화(%p)','일평균 증감(억원)'],horizontal=True,key='sector_axis')
    st.caption('민트 · 금액과 비중 모두 증가　 주황 · 모두 감소　 파랑 · 그 외')
    plot_changes(rows,field)
    frame=pd.DataFrame(rows).sort_values(field,ascending=False)
    with st.expander('전체 업종 금액과 비중 비교표'):
        st.dataframe(frame.round(3),hide_index=True,width='stretch')
    export(frame.round(5),'전체 업종 비교 CSV','comparison',mode,n,stats)
    st.subheader('관심 업종 비교' if mode=='BASKET' else '지수별 비교')
    options=list(series[now[-1]])
    options=[k for k in options if k in set(frame['업종'])]
    preferred={'KRX':'KRX 반도체','BASKET':'반도체','KOSPI':'전기전자','KOSDAQ':'전기전자'}[mode]
    selected=st.selectbox('기준 업종',options,index=options.index(preferred) if preferred in options else 0,key='sector_focus_'+mode)
    focus=next(x for x in rows if x['업종']==selected)
    st.write(f"**{selected} · {focus['구분']}**")
    st.write(f"일평균 {focus['이전 일평균(억원)']:,.1f} → {focus['현재 일평균(억원)']:,.1f}억원　·　비중 {focus['이전 비중(%)']:.2f}% → {focus['현재 비중(%)']:.2f}%")
    other=[x['업종'] for x in rows if x['업종']!=selected and x['구분']=='금액·비중 증가']
    st.caption('같은 기간 금액과 비중이 함께 늘어난 다른 업종 · '+(' / '.join(other) or '없음'))
    choices=[k for k in options if k!=selected]
    additional=st.multiselect('함께 볼 업종 · 최대 3개',choices,default=other[:2],max_selections=3,key='sector_others_'+mode+'_'+selected)
    measure=st.radio('30거래일 추이',['일별 비중(%)','일별 거래대금(억원)'],horizontal=True,key='sector_trend')
    trend=pd.DataFrame({k:[None if v[k] is None else 100*v[k]/v['시장'] if measure=='일별 비중(%)' else v[k]/EOK
                           for v in series.values()] for k in [selected]+additional},index=list(series))
    trend.index.name='기준일'
    st.line_chart(trend,height=255,color=[MINT,GOLD,BLUE,'#e1a3e4'][:len(trend.columns)])
    sheet=trend.round(5).reset_index()
    sheet.insert(1,'지표',measure)
    export(sheet,'30거래일 비교 CSV','trend',mode,n,stats)
    if mode=='BASKET':
        st.subheader(selected+' 구성 종목')
        detail=pd.DataFrame(members(data,selected,n,stats))
        st.dataframe(detail.round(2),hide_index=True,width='stretch')
        export(detail.round(4),'구성 종목 거래대금 CSV','stocks',mode,n,stats)
    with st.expander('계산 기준과 자료 범위'):
        st.write('최근 구간과 바로 이전의 같은 길이 구간을 비교합니다. 비중은 구간 내 업종 거래대금 합계를 같은 기간 시장 거래대금 합계로 나눈 값입니다. 증감액은 일평균 기준입니다.')
        st.write('관심 업종은 대표 보통주를 한 업종에 한 번씩 배정한 자체 표본입니다. 복수 사업을 하는 회사의 다른 매출 부문은 구분하지 않습니다. 거래 공백이 있으면 그 기간의 업종 비교를 보류합니다.')
        st.write('KRX 공식 업종지수와 관심 업종은 구성 및 시장 범위가 다릅니다. NXT와 ETF 거래대금은 포함하지 않으며, 급락 위험 점수에도 반영하지 않습니다.')


def render():
    mode=st.radio('자료 선택',list(MODES),format_func=MODES.get,horizontal=True,key='sector_mode')
    n=st.radio('비교 기간',[1,5,10],index=1,format_func=lambda x:f'{x}거래일',horizontal=True,key='sector_days')
    try:
        body(mode,n)
    except (ValueError,KeyError,TypeError,IndexError,AttributeError,ArithmeticError) as e:
        st.warning('업종 자료 확인 대기 · '+(str(e)[:100] if isinstance(e,ValueError) else '기준일과 구성 종목을 확인하고 있습니다.'))
