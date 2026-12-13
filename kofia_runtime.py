"""Read-only Streamlit fallback. Never writes to the checkout or sends user input."""
import json
from datetime import datetime
from functools import partial
from threading import Lock, Thread
import time
import streamlit as st
from scripts.collect_kofia_liquidity import DEST, KST, request_chunk, update, ValidationError


@st.cache_resource(show_spinner=False)
def _state():
    return dict(lock=Lock(), result={}, next_check=0, busy=False, message='')


def current():
    disk=json.loads(DEST.read_text(encoding='utf-8'))
    live=_state()['result']
    if (live.get('latest_date',''),live.get('collected_at_kst','')) > (disk.get('latest_date',''),disk.get('collected_at_kst','')):
        return live
    return disk


def _refresh(state, saved):
    message='금투협 확인 보류 · 기존 확인값 유지'
    try:
        live=update(saved, datetime.now(KST).date(), partial(request_chunk, timeouts=(10,)))
        state['result']=live
        message=f"금투협 대조 완료 · {live['latest_date']} 기준"
    except ValidationError:
        message='금투협 자료 검증 보류 · 기존 확인값 유지'
    except (OSError, ValueError, KeyError, TypeError):
        message='금투협 응답 지연 · 기존 확인값 유지'
    finally:
        with state['lock']:
            stamp=datetime.now(KST).strftime('%m/%d %H:%M')
            state.update(busy=False, message=f'{stamp} · {message}', next_check=time.monotonic()+3600)


def check_if_needed(sessions, manual=False):
    """Run once per hour at most, when behind the previous exchange session."""
    state=_state()
    try:
        saved=current()
        if not manual and len(sessions)>1 and saved['latest_date']>=sorted(sessions)[-2]:
            return
        with state['lock']:
            if state['busy'] or time.monotonic()<state['next_check']:
                return
            state['busy']=True
        if manual:
            _refresh(state,saved)
        else:
            Thread(target=_refresh,args=(state,saved),daemon=True).start()
    except (OSError, ValueError, KeyError, TypeError):
        return


def status():
    state=_state()
    return '금투협 공식 자료 확인 중' if state['busy'] else state['message']
