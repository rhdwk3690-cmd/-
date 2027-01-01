"""One shared pending close lookup per credential version and data revision."""
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import streamlit as st


@st.cache_resource(show_spinner=False)
def _pool():
    return ThreadPoolExecutor(max_workers=1, thread_name_prefix="market-close")


@st.cache_resource(ttl=600, max_entries=4, show_spinner=False)
def pending(version, day, revision, _load, _args):
    return _pool().submit(_load, *_args), monotonic()


def ready(job):
    future, started = job
    if future.done():
        return True

    @st.fragment(run_every=3)
    def watch():
        if future.done():
            st.rerun()
        elif monotonic() - started < 45:
            st.caption('한투 마감 조회 중 · KRX 확정 자료와 한투 수신값의 기준일을 확인하세요.')
        else:
            st.caption('한투 마감 지연 · KRX 확정 자료와 한투 수신값의 기준일을 확인하세요.')
    watch()
    return False
