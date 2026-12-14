from datetime import datetime
from zoneinfo import ZoneInfo
from html import escape
import pandas as pd
import streamlit as st
from dashboard_quality import saved
from scripts.market_watch import evaluate

def render(audits):
    day=saved('kr_flow').get('date')
    today=datetime.now(ZoneInfo('Asia/Seoul')).date()
    items=[]
    cards=[]
    for market in ('KOSPI','KOSDAQ'):
        try:
            r=evaluate(market,saved('krx_indices'),saved('pulse_breadth'),audits.get(market,{}),day,today)
        except (KeyError,ValueError,TypeError,IndexError,ArithmeticError) as e:
            why=escape(str(e)) if isinstance(e,ValueError) else '원자료 확인 필요'
            cards.append(f'<section class="watch"><strong>{market} · 판정 보류</strong><div>{why}</div></section>')
            continue
        level=r['level']
        tone={'급락 발생':'shock','경계':'shock','주의':'check'}.get(level,'observe')
        flags=[]
        for label,flag,value,rule in r['evidence']:
            flags.append(f'<span class="{"hit" if flag else "clear"}">{"● " if flag else "○ "}{label}</span>')
            items.append({'기준일':day,'시장':market,'구분':level,'조건':label,'해당':'예' if flag else '아니오','관측값':value,'기준':rule})
        cards.append(f'<section class="watch {tone}"><div class="desk-line"><strong>{market}　<b>{level}</b></strong>'
                     f'<span>해당 {len(r["hits"])}/4</span></div><div class="risk-flags">{"".join(flags)}</div>'
                     f'<div>하루 {r["move"]:+.2f}%　·　20일 최고 종가 대비 {r["draw"]:+.2f}%</div></section>')
    with st.container(horizontal=True,vertical_alignment='center',key='watch_title'):
        st.subheader('급락 위험 점검',anchor=False,width='content')
        st.caption(f'{day or "자료 대기"} 종가 기준')
    st.html('<div class="desk-pair">'+''.join(cards)+'</div>')
    with st.expander('급락 위험 조건과 계산 근거'):
        st.write('2개 이상 또는 상승 쏠림 단독이면 주의, 3개 이상은 경계입니다. 이미 하루에 3% 이상 내렸다면 급락 발생으로 구분합니다.')
        st.caption('연구용 기준입니다. 급락 확률을 예측하지 않으며 관찰 상태에서도 손실이 날 수 있습니다. 장중 알림은 제공하지 않습니다.')
        if items:
            frame=pd.DataFrame(items)
            st.dataframe(frame[['시장','조건','해당','관측값','기준']],hide_index=True,width='stretch')
            st.download_button('위험 조건 CSV',frame.to_csv(index=False).encode('utf-8-sig'),f'market_watch_{day}.csv','text/csv')
