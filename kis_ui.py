"""Server-only credentials. Anonymous quote display requires an explicit deployment setting."""
from datetime import datetime
from hashlib import sha256
from time import monotonic

import streamlit as st
from dashboard_notes import note

from scripts.kis_quotes import Access, Feed, KST, market_window, provisional_adr


def config():
    try:
        section = st.secrets.get('kis', {})
        keys = [section.get(k) for k in ('app_key','app_secret')]
        if not all(isinstance(s,str) and s.strip() for s in keys):
            return None
        key, secret = (s.strip() for s in keys)
        if (not key.isascii() or not secret.isascii() or key == secret
                or any(c.isspace() for c in key+secret)):
            return None
        # Only an explicit TOML boolean on the server enables publishing.
        # Missing or malformed passwords must never make private quotes public.
        public = section.get('public_quotes',False) is True
        password = None if public else section.get('view_password','').strip()
        if not public and (not 16<=len(password)<=256
                           or password in (key,secret,'새로 만든 16자 이상의 전용 비밀번호')):
            return None
        version = sha256(repr((key,secret,password,public)).encode()).hexdigest()
        return key, secret, password, version
    except Exception:
        return None


@st.cache_resource(show_spinner=False)
def _access():
    return Access()


@st.cache_resource(show_spinner=False, max_entries=1)
def _feed(version):
    return Feed()


def granted(cfg):
    if not cfg:
        return False
    if cfg[2] is None:
        return True
    return (st.session_state.get('_kis_version') == cfg[-1]
            and monotonic() < st.session_state.get('_kis_until',0))


def lock():
    st.session_state.pop('_kis_first', None)
    st.session_state.pop('_kis_version', None)
    st.session_state.pop('_kis_until', None)


def live_pair_snapshot():
    """KIS index pair for granted viewers (public mode or unlocked owner).

    Returns (snapshot, issue). On a KIS failure the snapshot is the last
    dated one received, so callers can show it with its date/time label
    instead of substituting another source.
    """
    cfg = config()
    if not granted(cfg):
        return None, '한투 연결 대기'
    snap, issue = _feed(cfg[-1]).get(cfg[0],cfg[1])
    import kis_last_store as _store
    if snap:
        _store.save_snapshot(cfg[-1], snap)
    else:
        snap = _store.load_snapshot(cfg[-1])
        if snap:
            issue = issue or '마지막 수신값 표시 중'
    return snap, issue


def public_pair():
    """Only use a dated, public, same-day pair. Reuse the existing server feed."""
    cfg = config()
    if not cfg or cfg[2] is not None:
        return None
    snap, issue = _feed(cfg[-1]).get(cfg[0],cfg[1])
    now = datetime.now(KST)
    if (not snap or not snap.sessions or snap.sessions[-1] != now.date().isoformat()
            or snap.received.date() != now.date()
            or (market_window(now) and (now-snap.received).total_seconds()>20)):
        return None
    return snap


def render():
    cfg = config()
    if granted(cfg):
        live()
        return
    lock()
    if not cfg:
        st.caption('한투 장중 시세 · 연결 대기')
        return
    with st.expander('한투 장중 시세 · 개인 전용'):
        with st.form('kis_owner',clear_on_submit=True):
            st.caption('시세 조회 전용 · 최대 8시간 유지 · 한투 로그인 비밀번호나 API 키를 입력하지 마세요.')
            pw = st.text_input('시세 전용 비밀번호',type='password',max_chars=256)
            if st.form_submit_button('한투 시세 열기'):
                problem = _access().verify(pw,cfg[2])
                if problem:
                    st.warning(problem)
                else:
                    st.session_state['_kis_first'] = True
                    st.session_state['_kis_version'] = cfg[-1]
                    st.session_state['_kis_until'] = monotonic()+8*3600
                    st.rerun()


@st.fragment(run_every=5)
def live():
    cfg = config()
    if not granted(cfg):
        lock()
        st.rerun()
        return
    public = cfg[2] is None
    with st.container(border=True):
        if public:
            lock()
            st.markdown('**한투 장중 시세**')
            refresh = False
        else:
            with st.container(horizontal=True,vertical_alignment='center'):
                st.markdown('**한투 장중 시세**')
                refresh = st.button('다시 조회',key='kis_refresh')
                if st.button('잠금',key='kis_lock'):
                    lock()
                    st.rerun()
                    return
            refresh = st.session_state.pop('_kis_first',False) or refresh
        snap, issue = _feed(cfg[-1]).get(cfg[0],cfg[1],refresh)
        import kis_last_store as _store
        if snap:
            _store.save_snapshot(cfg[-1], snap)
        else:
            snap = _store.load_snapshot(cfg[-1])
            if snap:
                issue = issue or '마지막 수신값 표시 중'
        if not snap:
            st.warning(issue or '시세 확인 중')
            return
        if issue:
            st.warning(f'한투 수신 대기 · {issue} · 아래는 마지막 수신값입니다.')
        now = datetime.now(KST)
        today = now.date().isoformat()
        day = snap.sessions[-1] if snap.sessions else None
        active = market_window(now)
        if active and (now-snap.received).total_seconds()>20:
            st.caption('장중 조회 재개 대기 · 다음 조회에서 갱신합니다.')
            return
        mode = '장중 5초 간격 조회' if active else '정규장 시간 외 · 수동 조회'
        if public and not active:
            mode = '정규장 시간 외 · 최근 조회값'
        stamp=day or '거래일 미확인'
        st.caption(f'{stamp} 기준 · {mode} · {snap.received:%m/%d %H:%M:%S} 조회 (한국시간)')
        trend=None
        if day == today and not st.session_state.get('portal_snapshot'):
            from scripts.kis_quotes import pending_trend
            from dashboard_quality import saved
            trend=pending_trend(snap,saved('krx_indices'))
        if day != today:
            st.info('오늘 거래일 확인 대기 · 최근 응답만 표시하며 장중 신호는 보류합니다.')
        for col, label, q in zip(st.columns(2),('코스피','코스닥'),snap.indices):
            with col:
                st.metric(label, f'{q.price:,.2f}', f'{q.change:+.2f}%', delta_color='inverse')
                st.caption(f'상승 {q.up:,} · 보합 {q.flat:,} · 하락 {q.down:,}')
                if trend:
                    m20,m50,m200,score=trend[0 if label=='코스피' else 1]
                    st.caption(f'잠정 추세 {score}/4 · 20일선 {m20:,.1f} · 50일선 {m50:,.1f} · 200일선 {m200:,.1f}')
                if active and day == today and q.divergence:
                    st.warning('지수 상승에도 하락 종목이 더 많아요.')
        if day == today and not st.session_state.get('portal_snapshot'):
            from dashboard_quality import saved
            adr = provisional_adr(snap, saved('pulse_breadth'))
            if adr is not None:
                st.markdown(f'**ADR20 추정 {adr:.1f}%**')
                note('직전 19거래일 KRX 집계에 오늘 한투 등락 종목 수를 더했습니다. 종목 범위가 달라 마감값과 차이가 날 수 있습니다.')
            else:
                st.caption('ADR20 추정 보류 · 직전 19거래일 자료와 집계 범위를 확인 중입니다.')
        if trend:
            note('잠정 추세는 직전 KRX 종가 이력에 한투 지수를 더해 계산합니다. DD·FTD와 추천 현금 비중은 KRX 확정값을 유지합니다.')
        else:
            note('한투 조회값은 KRX 마감 판정과 추천 현금 비중에 반영하지 않습니다.')
