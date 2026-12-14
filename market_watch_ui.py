from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
from html import escape
import streamlit as st
from dashboard_quality import saved
from scripts.market_watch import evaluate

def render(audits):
    day=saved('kr_flow').get('date')
    today=datetime.now(ZoneInfo('Asia/Seoul')).date()
    st.subheader('급락 위험 점검')
    items=[]
    cards=[]
    for market,name in [('KOSPI','코스피'),('KOSDAQ','코스닥')]:
        try:
            r=evaluate(market,saved('krx_indices'),saved('pulse_breadth'),audits.get(market,{}),day,today)
        except (KeyError,ValueError,TypeError,IndexError,ArithmeticError) as exc:
            reason=escape(str(exc)) if isinstance(exc,ValueError) else '원자료 확인 필요'
            cards.append(f'<article class="watch"><strong>{name} · 판정 보류</strong><p>{reason}</p></article>')
            continue
        level=r['level']
        tone={'급락 발생':'shock','경계':'shock','주의':'caution'}.get(level,'normal')
        condition=' · '.join(r['hits']) or '해당 조건 없음'
        marks=''.join(f'<i class="{"hit" if j<len(r["hits"]) else ""}"></i>' for j in range(4))
        cards.append(f"""<article class="watch {tone}">
            <div><strong>{name}</strong><b>{level}</b><em>{r['move']:+.2f}%</em></div>
            <div><span>20일 고점 대비</span><strong>{r['draw']:+.2f}%</strong></div>
            <div class="watch-rule"><span>점검 조건 {len(r['hits'])}/4</span><div aria-hidden="true">{marks}</div></div>
            <small>{escape(condition)}</small></article>""")
        for label,flag,value,rule in r['evidence']:
            items.append({'기준일':day,'시장':market,'구분':level,'조건':label,'해당':'예' if flag else '아니오','관측값':value,'기준':rule})
    st.html('<div class="watch-grid">'+''.join(cards)+'</div>')
    st.caption(f'{day or "자료 대기"} 종가 기준 · 하루 3% 이상 하락하면 점검 조건 수와 관계없이 급락으로 표시합니다.')
    with st.expander('급락 위험 조건과 계산 근거'):
        st.write('2개 이상 또는 상승 쏠림 단독이면 주의, 3개 이상은 경계입니다. 이미 하루에 3% 이상 내렸다면 급락 발생으로 구분합니다.')
        st.caption('연구용 기준입니다. 급락 확률을 예측하지 않으며 관찰 상태에서도 손실이 날 수 있습니다. 장중 알림은 제공하지 않습니다.')
        if items:
            frame=pd.DataFrame(items)
            st.dataframe(frame[['시장','조건','해당','관측값','기준']],hide_index=True,width='stretch')
            st.download_button('위험 조건 CSV',frame.to_csv(index=False).encode('utf-8-sig'),f'market_watch_{day}.csv','text/csv')
