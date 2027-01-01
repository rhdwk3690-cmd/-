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
        # A delayed KRX file must not suppress checks for a later KOFIA release.
        from datetime import timedelta
        today=datetime.now(KST).date()
        prev=today-timedelta(days=1)
        from scripts.kr_sessions import session
        prev=session(prev)
        prior=[prev.isoformat()]+[day for day in sessions if day<today.isoformat()]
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


def supplement(base, data, sessions):
    """Return a view only. Never write broker-rounded values to FreeSIS history."""
    from scripts.collect_kofia_liquidity import SOURCE
    if (not data or base.get('status')!='official_source_validated'
            or base.get('source')!=SOURCE or base.get('unit')!='KRW_million'):
        return base
    rows,_,stamp=data
    end=base['latest_date']
    if not rows or rows[0]['기준일']<=end or end!=base['history'][-1]['date']:return base
    by_day={r['기준일']:r for r in rows}
    if len(by_day)!=len(rows) or end not in by_day:return base
    latest=rows[0]['기준일']
    if latest!=max(by_day) or latest>stamp.date().isoformat():return base
    if any(end<d<=latest and d not in by_day for d in sessions):return base
    fields={'deposit_million_krw':'예탁금','credit_million_krw':'신용융자'}
    def amounts(row):return {k:round(row[col]*100) for k,col in fields.items()}
    # The final common row must agree, allowing a rounding difference of 1억.
    if any(abs(base['history'][-1][k]-v)>100 for k,v in amounts(by_day[end]).items()):return base
    appended=[]
    before=datetime.fromisoformat(end)
    for d in sorted(k for k in by_day if k>end):
        current_day=datetime.fromisoformat(d)
        values=amounts(by_day[d])
        if current_day.weekday()>=5 or (current_day-before).days>7 or min(values.values())<=0:return base
        appended.append(dict(date=d,**values))
        before=current_day
    history=base['history']+appended
    return dict(source='FreeSIS + KIS',status='kis_crosschecked',unit='KRW_million',
                history=history,latest_date=latest,official_through=end,
                collected_at_kst=stamp.isoformat(),observations=len(history))


def display(cached_only=False):
    base=for_view()
    try:
        from kis_ui import granted,config
        from kis_activity_ui import read,_book
        from dashboard_quality import saved
        cfg=config()
        if not granted(cfg):return base
        if cached_only:
            book,_=_book(cfg[-1])
            data=book.get(('funds',''),(None,))[0]
        else:
            data,_=read('funds')
        return supplement(base,data,saved('krx_indices'))
    except (ValueError,TypeError,KeyError,OSError,IndexError,ArithmeticError):
        return base


def source_label(obj):
    if obj.get('status')=='kis_crosschecked':
        return f"한투 일별 잔고 · {obj['official_through']}까지 금투협 FreeSIS · 이후 한투 억원 단위"
    return '금융투자협회 FreeSIS'
