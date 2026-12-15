"""Server-configured owner-only deployments. No public input for API tokens."""
from datetime import datetime
import os
import streamlit as st
from dashboard_notes import note
from scripts.data_portal import Client,HISTORY,KST,PortalError,refresh,SOURCE

def enabled():
    return os.getenv('PORTAL_PRIVATE','').lower()=='true'

def sync():
    if not enabled():return
    key=os.environ.get('DATA_GO_KR_SERVICE_KEY','').strip()
    if not key:
        st.warning('비공개 포털 연결 대기 · 서버에 인증키가 없습니다. 기존 자료를 표시합니다.')
        return
    from dashboard_quality import saved
    now=datetime.now(KST)
    # Dates alone cannot trigger a retry after an afternoon publication delay.
    slot=now.strftime('%Y%m%d%H')
    if st.session_state.get('portal_attempt')!=slot or st.session_state.get('refresh_indices'):
        base={k:saved(k) for k in ('kr_flow',*HISTORY)}
        try:
            with st.spinner('금융위원회 주식·지수·ETF 자료 검증 중'):
                payload,checks=refresh(Client(key),base,now)
            old=saved('kr_top_technicals')
            payload['kr_top_technicals']=old if old.get('date')==payload['kr_flow']['date'] else {}
            st.session_state['portal_snapshot']=payload
            st.session_state['portal_check']=checks
            st.session_state.pop('portal_error',None)
        except PortalError as exc:
            st.session_state['portal_error']=str(exc)
        except Exception:
            st.session_state['portal_error']='자료 형식 또는 종목 범위 확인 필요'
        st.session_state['portal_attempt']=slot
    if st.session_state.get('portal_error'):
        st.warning('포털 갱신 보류 · '+st.session_state['portal_error']+' · 기존 자료 유지')
    if st.session_state.get('portal_snapshot'):
        day,labels=st.session_state['portal_check']
        st.caption(f"{SOURCE} · {saved('kr_flow')['date']} 기준 · 다음 영업일 13시 이후 공개 · {day} 대조 완료({', '.join(labels)})")

def technical_panel():
    snapshot=st.session_state.get('portal_snapshot')
    if not enabled() or not snapshot:return
    from scripts.data_portal import bars,technicals
    from dashboard_quality import saved
    if saved('kr_top_technicals').get('date')==snapshot['kr_flow']['date']:return
    note('포털에서 90거래일을 조회합니다. 첫 실행은 하루에 여러 페이지씩 요청하므로 시간이 걸립니다.')
    if not st.button('포털에서 90일 추세 계산'):return
    bar=st.progress(0)
    try:
        client=Client(os.environ['DATA_GO_KR_SERVICE_KEY'])
        cache=st.session_state.setdefault('portal_bars',{})
        for d in set(cache)-set(sorted(snapshot['krx_indices'])[-90:]):del cache[d]
        def get_day(day):
            if day not in cache:cache[day]=bars(client.fetch('stock',day))
            return cache[day]
        snapshot['kr_top_technicals']=technicals(snapshot,get_day,bar.progress)
    except Exception:
        st.warning('추세 계산을 보류했습니다. 날짜별 시세와 인증키 호출 한도를 확인하세요.')
    finally:
        bar.empty()
