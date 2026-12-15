"""One rate-limited closing scan shared by authorized dashboard sessions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Lock
from time import monotonic
import streamlit as st

from scripts.kis_activity import request
from scripts.kis_quotes import KST, QuoteError, market_window
from scripts.kis_close import CloseMismatch, broker_day, closing_rank, technical
from kis_ui import config, granted, _feed
from dashboard_quality import saved


@st.cache_resource(max_entries=3,show_spinner=False)
def _state(version):
    # Cache only scans using per-stock closing date and value checks.
    return Lock(), ThreadPoolExecutor(max_workers=1,thread_name_prefix='kis-screen'), {}


def _scan(feed,key,secret,index,state):
    def call(*args):
        return request(feed,key,secret,*args)
    now=datetime.now(KST)
    day=max(index)
    days=sorted(index)[-90:]
    rankings=closing_rank(call,now,day)
    # A stock outside one market's first 100 may still be in the combined 200.
    # Infer its market only if the other market's prefix covers the cutoff.
    kospi=closing_rank(call,now,day,'0001',100)
    kosdaq=closing_rank(call,now,day,'1001',100)
    groups={'KOSPI':kospi,'KOSDAQ':kosdaq}
    known={r['종목코드']:m for m,group in groups.items() for r in group}
    if len(known)!=200:
        raise QuoteError('시장별 종목 중복')
    cutoff=rankings[-1]['거래대금(원)']
    for m,group in groups.items():
        if group[-1]['거래대금(원)']>=cutoff:
            continue
        if any(r not in rankings for r in group if r['거래대금(원)']>cutoff):
            raise QuoteError('시장 순위 불일치')
    for r in rankings:
        code=r['종목코드']
        if code not in known:
            possible=[m for m,g in groups.items() if g[-1]['거래대금(원)']>=r['거래대금(원)']]
            if len(possible)!=1:raise QuoteError('시장 구분 대기')
            known[code]=possible[0]
    for m,group in groups.items():
        subset=[r for r in rankings if known[r['종목코드']]==m][:100]
        if subset!=group[:len(subset)]:raise QuoteError('시장별 거래대금 대조 대기')
    stocks={}
    for r in rankings+kospi+kosdaq:
        code=r['종목코드']
        stocks[code]=dict(ticker=code,name=r['종목명'],market=known[code],
                          close=r['가격(원)'],traded_krw=r['거래대금(원)'])
    state['total']=len(stocks)
    rows={}
    consecutive=0
    for code,stock in stocks.items():
        if state.get('cancel'):return
        try:
            indicators=technical(call,stock,days,index)
            consecutive=0
        except CloseMismatch:
            raise
        except (ValueError,KeyError,TypeError,QuoteError,ArithmeticError):
            indicators=dict(issue='일봉 확인 대기')
            consecutive+=1
            if consecutive>=6:raise QuoteError('일봉 수신 지연')
        rows[code]=dict(close=stock['close'],market=stock['market'],**indicators)
        state['count']=len(rows)
    leaders={}
    for m,group in groups.items():
        valid=[r for r in group if 'ret20' in rows[r['종목코드']]]
        if len(valid)<60:raise QuoteError('시장별 비교 자료 부족')
        best=sorted(valid,key=lambda r:(rows[r['종목코드']]['ret20'],r['종목코드']),reverse=True)[:20]
        leaders[m]=[{'종목명':r['종목명'],'종목코드':r['종목코드'],
                     '20일 수익률(%)':round(rows[r['종목코드']]['ret20'],2),
                     '20일 RS(%p)':round(rows[r['종목코드']]['rs20'],2)} for r in best]
    state['rankings']=rankings
    top=[stocks[r['종목코드']] for r in rankings]
    return (dict(date=day,status='preview',date_quality='kis_close',top200=top),index,
            dict(source='KIS close',date=day,days=days,start=days[0],rows={s['ticker']:rows[s['ticker']] for s in top}),leaders)


def _run(*args):
    state=args[-1]
    try:
        state['result']=_scan(*args)
    except Exception:
        state['failed']=monotonic()


def launch(cfg,index):
    now=datetime.now(KST)
    day=max(index)
    if day!=broker_day(now) or market_window(now) or len(index)<90:return
    if day<=min(saved(k).get('date') or '' for k in ('kr_top_technicals','kr_rotation','kr_flow')):return
    lock,pool,cache=_state(cfg[-1])
    revision=tuple((d,index[d]['KOSPI'][0],index[d]['KOSDAQ'][0]) for d in sorted(index)[-90:])
    with lock:
        old=cache.get('scan',{})
        if old.get('revision')==revision:
            if 'failed' not in old or monotonic()-old['failed']<900 or old['tries']>=3:return
        old['cancel']=True
        state=dict(day=day,revision=revision,tries=old.get('tries',0)+1 if old.get('day')==day else 1)
        cache['scan']=state
        pool.submit(_run,_feed(cfg[-1]),cfg[0],cfg[1],index,state)


def reconcile(version,hist):
    previous=st.session_state.get('_kis_compare')
    if previous and previous[0] in hist:
        day,prices=st.session_state.pop('_kis_compare')
        changed=any(abs(hist[day][m][0]-v)>.005 for m,v in prices.items())
        st.caption(day+(' · 한투와 종가 차이 · KRX 반영' if changed else ' · 한투·KRX 종가 일치'))
    state=_state(version)[2].get('scan',{})
    if state.get('day','')<max(hist):state['cancel']=True


def current(source,rank_only=False):
    cfg=config()
    if not granted(cfg) or st.session_state.get('portal_snapshot'):return
    now=datetime.now(KST)
    if market_window(now):return
    day=broker_day(now)
    if day<=(saved(source).get('date') or ''):return
    hist=saved('krx_indices')
    if not hist:return
    if max(hist)==day:launch(cfg,hist)
    state=_state(cfg[-1])[2].get('scan',{})
    if state.get('day')!=day:
        if max(hist)<day:
            from close_preview_ui import _load_close,extend
            from close_loader import pending,ready
            width=saved('pulse_breadth')
            rank=saved('kr_flow')
            listing={r['ticker']:r['market'] for r in rank.get('top200',[])}
            revision=(max(hist),max(width,default=''),rank.get('date'))
            job=pending(cfg[-1],day,revision,_load_close,(_feed(cfg[-1]),cfg[0],cfg[1],day,width,listing))
            if ready(job):
                try:launch(cfg,extend(hist,job[0].result()[0],day))
                except (ValueError,TypeError,KeyError,AttributeError,QuoteError):return
        state=_state(cfg[-1])[2].get('scan',{})
        if state.get('day')!=day:return
    field='rankings' if rank_only else 'result'
    if state.get(field):return state[field]
    if 'failed' in state:
        st.caption('한투 마감 대조 대기 · 기존 자료 표시')
        return
    @st.fragment(run_every=15)
    def watch_scan():
        if state.get(field) or 'failed' in state or state.get('cancel') or broker_day(datetime.now(KST))!=day:
            st.rerun()
        else:
            st.caption(f"한투 {day} 마감 조회 중 · {state.get('count',0)}/{state.get('total',200)}")
    watch_scan()
