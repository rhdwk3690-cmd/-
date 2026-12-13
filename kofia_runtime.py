"""Read-only Streamlit fallback. Never writes to the checkout or sends user input."""
import json
from urllib.error import HTTPError
from datetime import datetime
from functools import partial
from threading import Lock, Thread
import time
import streamlit as st
from scripts.collect_kofia_liquidity import DEST, KST, request_chunk, update, ValidationError


@st.cache_resource(show_spinner=False)
def _state():
    return dict(lock=Lock(),result={},next_check=0,busy=False,message='',failures=0)


def current():
    disk=json.loads(DEST.read_text(encoding='utf-8'))
    live=_state()['result']
    if (live.get('latest_date',''),live.get('collected_at_kst','')) > (disk.get('latest_date',''),disk.get('collected_at_kst','')):
        return live
    return disk


def _refresh(state, saved):
    message='금투협 확인 보류 · 기존 확인값 유지'
    delay=3600
    failures=state['failures']+1
    try:
        live=update(saved, datetime.now(KST).date(), partial(request_chunk, timeouts=(8,18)))
        failures=0
        state['result']=live
        message=f"금투협 대조 완료 · {live['latest_date']} 기준"
    except ValidationError as exc:
        if isinstance(exc.__cause__,HTTPError):
            delay=24*3600
            message=f'금투협 HTTP {exc.__cause__.code} · 자동 재요청 보류'
        else:
            message='금투협 날짜·단위·자료 형식 검증 보류 · 기존 확인값 유지'
    except (OSError, ValueError, KeyError, TypeError):
        delay=(900,1800,3600)[min(failures-1,2)]
        message='금투협 응답 지연 · 기존 확인값 유지'
    finally:
        with state['lock']:
            stamp=datetime.now(KST).strftime('%m/%d %H:%M')
            state.update(busy=False, message=f'{stamp} · {message}', failures=failures,next_check=time.monotonic()+delay)


def check_if_needed(sessions, manual=False):
    """Single flight. Back off after failures and check the last completed session."""
    state=_state()
    try:
        saved=current()
        prior=[day for day in sessions if day<datetime.now(KST).date().isoformat()]
        if not manual and prior and saved['latest_date']>=max(prior):return
        with state['lock']:
            if state['busy'] or time.monotonic()<state['next_check']:
                return False
            state['busy']=True
        try:
            Thread(target=_refresh,args=(state,saved),daemon=True).start()
        except RuntimeError:
            with state['lock']:state['busy']=False
            return False
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return


def status():
    state=_state()
    if state['busy']:return '금투협 공식 자료 확인 중 · 기존 값은 계속 표시합니다.'
    seconds=state['next_check']-time.monotonic()
    return state['message']+(f' · 재확인 가능 시간까지 약 {int(seconds//60)+1}분' if seconds>0 else '')

def for_view():
    verified=current()
    local=st.session_state.get('freesis_local')
    if local and local['latest_date']>verified['latest_date']:return local
    return verified
