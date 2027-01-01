"""Study view only. Leadership measures never change the alert score."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
from math import isfinite
import pandas as pd
import streamlit as st
from dashboard_notes import note
from dashboard_quality import saved

NAMES={'KOSPI':'코스피','KOSDAQ':'코스닥'}


from scripts.kr_sessions import age as session_age

def snapshot():
    data=saved('kr_rotation')
    rank=saved('kr_flow')
    if st.session_state.get('portal_snapshot'):
        return None,'기본 KRX 자료로 돌아오면 주도주 찾기를 확인할 수 있어요.'
    try:
        calendar=sorted(saved('krx_indices'))
        day=data['date']
        if (data['version']!=1 or data['source']!='KRX Open API' or rank.get('status')!='verified'
            or not day==rank['date']==calendar[-1] or calendar[-6]!=data['base']
            or not 0<=session_age(datetime.now(ZoneInfo('Asia/Seoul')).date(),date.fromisoformat(day))<=4):
            return None,'KRX 종목·지수와 주도주 자료의 기준일 확인 대기'
        for m in NAMES:
            hist=data[m]['history']
            if sorted(hist)!=calendar[-20:]:
                raise ValueError()
            for r in hist.values():
                if not (16<=r['valid']<=20 and 0<=r['wins']<=r['valid'] and 0<=r['covered']<=r['valid']
                        and 0<=r['qualified']<=r['entered']<=20 and
                        all(isfinite(r[k]) for k in ('index5','old_pp','new_pp'))):
                    raise ValueError()
            members=data[m]['members']
            current=hist[day]
            if (len(members)!=20+current['entered'] or len({x['code'] for x in members})!=len(members)
                or any(sum(x[k] for x in members)!=20 for k in ('old','now'))
                or sum(x['candidate'] for x in members)!=current['qualified']
                or sum(x['old'] and x['beat'] for x in members)!=current['wins']):
                raise ValueError()
        return data,''
    except (KeyError,IndexError,ValueError,TypeError,AttributeError):
        return None,'주도주 자료를 확인 중입니다. 날짜와 종목 수가 맞으면 표시합니다.'


def buttons():
    data,reason=snapshot()
    for col,m in zip(st.columns(2),NAMES):
        if data:
            r=data[m]['history'][data['date']]
            info=f"기존 {r['wins']}/{r['valid']}개 지수 상회 · 새 후보 {r['qualified']}개"
        else:
            info='자료 확인 대기'
        if col.button(f'**{NAMES[m]} 주도주 찾기　↗**  \n{info}',key='miner_card_rotation_'+m,width='stretch',help=reason or data['date']):
            st.session_state['rotation_market']=m
            st.session_state['miner_signal_view']='주도주 찾기'
            st.rerun()


def details(data,m):
    rank=saved('kr_flow')
    names={k:x.get('name') for k,x in saved('kr_dart_quarters').get('rows',{}).items() if isinstance(x,dict)}
    names.update({s['ticker']:s['name'] for s in rank['top200']})
    rows=[]
    for item in data[m]['members']:
        group=('잔류' if item['now'] else '이탈') if item['old'] else ('교체 후보' if item['candidate'] else '기타 진입')
        rows.append({'구분':group,'종목명':names.get(item['code']) or item['code'],'종목코드':item['code'],
                     '5일 수익률(%)':item['r5'],'지수 대비(%p)':item['rs'],'거래대금 증감(%)':item['turn']})
    return pd.DataFrame(rows).sort_values('지수 대비(%p)',ascending=False)


def download(df,label,name):
    st.download_button(label,df.to_csv(index=False).encode('utf-8-sig'),name,'text/csv',
                       key='download_'+name,on_click='ignore',width='stretch')


def render():
    from broker_screen import current
    scan=current('kr_rotation')
    if scan:
        st.markdown(f"**한투 잠정 · {scan[0]['date']} · 시장별 거래대금 상위 100개 중 20일 수익률 상위 20개**")
        for market,table in scan[3].items():
            with st.expander(NAMES[market]+' 주도주 후보',expanded=market=='KOSPI'):
                st.dataframe(table,hide_index=True,width='stretch')
        st.markdown('**KRX 확정 · 5거래일 교체 분석**')
    data,reason=snapshot()
    if not data:
        st.info(reason)
        return
    m=st.radio('시장 선택',list(NAMES),format_func=NAMES.get,horizontal=True,key='rotation_market')
    day=data['date']
    history=data[m]['history']
    r=history[day]
    st.caption(f"KRX 종가 · {data['base']} → {day} · 5거래일간 {NAMES[m]} {r['index5']:+.2f}%")
    with st.container(border=True):
        a,b,c=st.columns(3)
        a.metric('지수를 이긴 기존 주도주',f"{r['wins']} / {r['valid']}")
        b.metric('상위 20개 신규 진입',f"{r['entered']}개")
        c.metric('이 중 교체 후보',f"{r['qualified']}개")
        st.write(f"기존 20개 중 **{20-r['entered']}개**가 순위를 지켰고 **{r['entered']}개**가 교체됐어요.")
        if r['valid']<20:
            st.caption(f"가격 비교가 어려운 기존 종목 {20-r['valid']}개는 지수 상회 집계에서 제외했습니다.")
        st.markdown('**시장 거래대금에서 차지하는 비중 변화**')
        a,b=st.columns(2)
        a.metric(f"기존 주도주 {r['covered']}개",f"{r['old_pp']:+.2f}%p")
        b.metric(f"교체 후보 {r['qualified']}개",f"{r['new_pp']:+.2f}%p")
        note('직전 5거래일 대비 최근 5거래일 · 거래대금 비중만으로 실제 자금 이동이나 순매수를 확인할 수 없어요.')
    st.subheader('종목별 변화')
    note('교체 후보는 새로 진입한 종목 중 5일 수익률이 양수이고 지수보다 높으며 거래대금도 증가한 종목입니다.')
    df=details(data,m)
    selection=st.radio('구분',['교체 후보','기타 진입','잔류','이탈','전체'],horizontal=True,key='rotation_filter')
    query=st.text_input('종목명 또는 코드',key='rotation_query',placeholder='선택한 구분에서 검색').strip()
    view=df if selection=='전체' else df[df['구분']==selection]
    if query:
        view=view[(view['종목명']+' '+view['종목코드']).str.contains(query,case=False,regex=False)]
    if len(view):
        st.dataframe(view.round(2),hide_index=True,width='stretch',
                     column_order=['종목명','구분','5일 수익률(%)','지수 대비(%p)','거래대금 증감(%)','종목코드'])
        download(view,f'표시 종목 {len(view)}개 CSV',f'leaders_{m}_{day}.csv')
    else:
        st.info('해당 종목이 없습니다. 구분이나 검색어를 바꿔 보세요.')
    trend=pd.DataFrame([{'기준일':d,'지수 상회':v['wins'],'교체 후보':v['qualified'],'비교 가능':v['valid'],
                         '신규 진입':v['entered'],'기존 비중 변화(%p)':v['old_pp'],'후보 비중 변화(%p)':v['new_pp'],
                         '지수 5일(%)':v['index5']} for d,v in sorted(history.items())]).set_index('기준일')
    st.subheader('최근 20거래일')
    mode=st.radio('추이 보기',['종목 수','거래대금 비중 변화','날짜별 표'],horizontal=True,key='rotation_mode')
    note('날짜마다 5거래일 전의 주도주를 새로 선정해 비교합니다.')
    if mode=='날짜별 표':
        st.dataframe(trend.iloc[::-1].round(2),width='stretch')
    else:
        cols=['지수 상회','교체 후보'] if mode=='종목 수' else ['기존 비중 변화(%p)','후보 비중 변화(%p)']
        st.line_chart(trend[cols],color=['#66e0ca','#e5a75d'],height=235)
    download(trend.reset_index(),'20거래일 추이 CSV',f'rotation_{m}_{day}.csv')
    with st.expander('주도주 선정 기준과 연구 결과'):
        st.write('시장별 당일 거래대금 100위 안에서 20거래일 수익률이 높은 20개를 선정합니다. 5거래일 전 명단과 오늘 명단을 비교해 잔류·이탈·신규 진입을 나눕니다.')
        st.write('거래대금은 두 구간의 합계를 비교합니다. 종목별 증감은 증가율, 집단별 비중 변화는 해당 시장 전체 거래대금 대비 비중의 차이입니다. 가격 단절과 결측은 비교에서 제외합니다.')
        st.write('2026년 1월~12월 11일의 220거래일을 분석했지만 기간에 따라 결과가 달라졌습니다. 이 지표는 급락 경보 점수에 포함하지 않습니다.')
        st.markdown('[연구 방법과 기간별 검증 보기](https://github.com/rhdwk3690-cmd/-/blob/research/market-internals-202612/docs/rotation.md)')
