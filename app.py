"""광부 투자터미널: sidebar single-navigation entrypoint.
Market dashboard; research home is value x trend; legacy Fear & Greed not loaded.
"""
import os
import pandas as pd
import numpy as np
import streamlit as st
from dashboard_notes import note, show_notes

st.set_page_config(page_title='광부 투자터미널', page_icon='⛏️', layout='wide', initial_sidebar_state='auto')
# Refresh old workers once after a deployment with file watching disabled.
import sys
import importlib
import threading
@st.cache_resource(show_spinner=False)
def _deployment_lock():
    return threading.RLock()

with _deployment_lock():
    for _name in ('scripts.collect_signal_close','scripts.kis_quotes','scripts.kis_activity',
                  'scripts.kis_close','scripts.kis_night','night_ui','kofia_runtime',
                  'dashboard_quality','terminal_ui','market_signal_qa','downturn_ui',
                  'rotation_ui','close_loader'):
        _mod = sys.modules.get(_name)
        if _mod is None or not getattr(_mod,'__file__', None) or getattr(getattr(_mod,'__spec__',None),'_initializing',False):
            continue
        _stamp = os.stat(_mod.__file__).st_mtime_ns
        if getattr(_mod,'_desk_loaded_stamp',None) != _stamp:
            importlib.reload(_mod)
            _mod._desk_loaded_stamp = _stamp

import terminal_ui as desk
desk.theme()

# Update both views together in long-lived Streamlit workers.
import importlib
import kis_activity_ui, market_brief_ui
for module in (kis_activity_ui, market_brief_ui):
    if not hasattr(module,'read_futures'):
        importlib.reload(module)

# Upgrade the shared scan as a unit when Streamlit keeps old imports alive.
from scripts import kis_close
if not hasattr(kis_close,'CloseMismatch'):
    importlib.reload(kis_close)
import broker_screen
if getattr(broker_screen,'CloseMismatch',None) is not kis_close.CloseMismatch:
    importlib.reload(broker_screen)


def _reload_if_changed(module):
    """Reload a page module only when its file changed since last load.

    fileWatcher is off, so a deploy can leave stale modules in a long-lived
    worker; checking mtime keeps that protection without paying a reload
    on every page entry.
    """
    import importlib, os
    try:
        stamp = os.stat(module.__file__).st_mtime_ns
    except (OSError, TypeError, AttributeError):
        return module
    key = '_reload_stamp_' + module.__name__
    if st.session_state.get(key) != stamp:
        importlib.reload(module)
        st.session_state[key] = stamp
    return module


def placeholder(title, description, next_steps):
    st.title(title)
    st.caption('⛏️ MINER’S TERMINAL | 단계별 기능 개발')
    st.info(description)
    st.subheader('연결 예정 항목')
    for step in next_steps:
        st.write('•', step)
    st.warning('데이터 소스와 수급 원자료가 검증되기 전까지 실제 수급 수치를 만들어 표시하지 않습니다.')


def etfs():
    # fileWatcher is off, so imported modules can stay stale after a push.
    import pulse_ui
    _reload_if_changed(pulse_ui)
    pulse_ui.show_etf()

def report():
    import report_ui
    _reload_if_changed(report_ui)
    report_ui.render()

def candidates():
    try:
        from action_gate import render_risk_banner
        render_risk_banner('종목 발굴')
    except Exception:
        pass
    import importlib, inspect, opportunity_ui
    if 'preview' not in inspect.signature(opportunity_ui.assemble).parameters:
        importlib.reload(opportunity_ui)
    code=opportunity_ui.render()
    if code and st.button('선택 종목 분석 열기',icon=':material/arrow_forward:',key='scan_jump'):
        st.session_state['study_request']=code
        st.switch_page(pages[9])

def individual():
    try:
        import stock_analysis_ui, watchlist_ui
        _reload_if_changed(watchlist_ui)
        _reload_if_changed(stock_analysis_ui)
        stock_analysis_ui.render()
    except Exception as exc:
        st.error(f'종목분석 화면 오류: {type(exc).__name__}: {str(exc)[:150]}')
        note('종합 상황판 및 수급 메뉴는 영향을 받지 않습니다.')

def research():
    """Read-only value x trend experimental results; legacy Fear & Greed disabled."""
    try:
        tab=st.radio('연구 선택',['TOP200 모의투자','변동성·현금 비중','기존 H1·H2 실험'],horizontal=True,key='research_tab',label_visibility='collapsed')
        if tab=='변동성·현금 비중':
            from vol_cash_ui import render as study
            note('연구용 예시 · 삼성전자, SK하이닉스, 삼성전기, 두산을 25%씩 보유하고 현금과 차입 없이 시작합니다.', short='모의투자 · 삼성전자·SK하이닉스·삼성전기·두산 각 25%')
            st.page_link(pages[7],label='계좌 방어에서 내 비중으로 비교하기',icon=':material/shield:')
            study({code+'.KS':.25 for code in ('005930','000660','009150','000150')},0)
            return
        if tab=='TOP200 모의투자':
            import backtest_ui as _research_module
        else:
            import strategy_research_ui as _research_module
        _reload_if_changed(_research_module)
        _research_module.render()
    except Exception as exc:
        st.error(f'전략 연구실 결과 화면 표시 오류: {type(exc).__name__}')
        st.caption('연구실 부가 모듈에 오류가 발생했습니다. 시장 신호·종합상황판은 계속 사용할 수 있습니다.')


# ── MARKET SIGNAL: 독립 홈 화면 ─────────────────────────────────────────
from datetime import datetime
from zoneinfo import ZoneInfo
from html import escape

SIGNAL_TICKERS = {'KOSPI': '^KS11', 'KOSDAQ': '^KQ11'}
KST = ZoneInfo('Asia/Seoul')


@st.cache_data(ttl=300, show_spinner=False)
def load_signal_data(ticker):
    import yfinance as yf
    raw = yf.download(
        ticker, period='3y', interval='1d', auto_adjust=False,
        progress=False, threads=False,
    )
    if raw is None or raw.empty:
        raise ValueError('Yahoo Finance 일봉 응답 없음')
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    if not {'Close', 'Volume', 'Low'}.issubset(raw.columns):
        raise ValueError('가격·거래량 필수 열이 누락됨')
    frame = raw.copy()
    frame.index = pd.DatetimeIndex(frame.index).tz_localize(None).normalize()
    frame = frame[~frame.index.duplicated(keep='last')].sort_index()
    for col in ('Close', 'Volume', 'Low'):
        frame[col] = pd.to_numeric(frame[col], errors='coerce')
    frame = frame.dropna(subset=['Close'])
    frame = frame[frame['Close'] > 0]
    if len(frame) < 205:
        raise ValueError(f'일봉 {len(frame)}개 — 최소 205개 필요')
    age = (datetime.now(KST).date() - frame.index[-1].date()).days
    if age < 0 or age > 7:
        raise ValueError(f'기준일이 현재와 크게 다름: {frame.index[-1]:%Y-%m-%d}')
    for days in (20, 50, 200):
        frame[f'MA{days}'] = frame['Close'].rolling(days).mean()
    return frame


def signal_snapshot(df):
    p = df['Close']
    last = df.iloc[-1]
    m20, m50, m200 = (float(last[f'MA{x}']) for x in (20, 50, 200))
    close = float(p.iloc[-1])
    conditions = [close > m20, m20 > m50, close > m200, m50 > m200]
    statuses = {0: ('경계', '#f87171'), 1: ('중립', '#fbbf24'), 2: ('양호', '#4ade80')}
    delta = p.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    if loss.iloc[-1] > 0:
        rsi = float(100 - 100 / (1 + gain.iloc[-1] / loss.iloc[-1]))
    elif gain.iloc[-1] > 0:
        rsi = 100.0
    else:
        rsi = float('nan')
    high_52 = float(p.tail(252).max()) if len(p)>=252 else float('nan')
    return {
        'close': close, 'date': df.index[-1],
        'pct': float(100 * (close / float(p.iloc[-2]) - 1)),
        'ma20': m20, 'ma50': m50, 'ma200': m200,
        'short': statuses[int(conditions[0]) + int(conditions[1])],
        'long': statuses[int(conditions[2]) + int(conditions[3])],
        'flags': conditions,
        'return20': float(100 * (close / float(p.iloc[-21]) - 1)),
        'return60': float(100 * (close / float(p.iloc[-61]) - 1)),
        'drawdown52': float(100 * (close / high_52 - 1)),
        'rsi': rsi,
    }


def signal_volume_ok(df):
    v = df['Volume']
    return bool(v.tail(27).notna().all() and (v.tail(27) > 0).all())


def dd_days(df):
    # 간이 DD: 최근 25거래일, 지수 -0.2% 이하 하락 + 전일 대비 거래량 증가.
    if not signal_volume_ok(df):
        return None
    close = df['Close']
    vol = df['Volume']
    down = (close.pct_change() <= -0.002) & (vol > vol.shift(1))
    return [day for day, yes in down.tail(25).items() if bool(yes)]


def ftd_candidate(df):
    # 정식 IBD FTD가 아닌 자체 정의의 반등 후보만 검출한다.
    if not signal_volume_ok(df):
        return None
    c, v, low = df['Close'], df['Volume'], df['Low'].fillna(df['Close'])
    results = []
    n = len(df)
    for trough in range(max(62, n - 75), n - 4):
        high60 = float(c.iloc[trough - 60:trough].max())
        if c.iloc[trough] > high60 * 0.92:
            continue
        if low.iloc[trough] > low.iloc[trough - 2:trough + 3].min():
            continue
        day1 = next(
            (j for j in range(trough + 1, min(trough + 5, n))
             if c.iloc[j] > c.iloc[j - 1]), None,
        )
        if day1 is None:
            continue
        for day in range(day1 + 3, min(day1 + 10, n)):
            if low.iloc[trough + 1:day + 1].min() < low.iloc[trough]:
                break
            if (c.iloc[day] >= c.iloc[day - 1] * 1.015
                    and v.iloc[day] > v.iloc[day - 1]
                    and c.iloc[day] > c.iloc[day1]):
                results.append(df.index[day])
                break
    if not results:
        return None
    latest = max(results)
    return latest if (n - df.index.get_loc(latest) - 1) <= 25 else None


def signal_stamp():
    from pathlib import Path
    root = Path(__file__).with_name('data')
    try:
        return tuple((root/(key+'.json')).stat().st_mtime_ns for key in
                     ('krx_indices','pulse_breadth','kr_flow','kr_market_regime_journal',
                      'kr_top_technicals','kr_rotation'))
    except OSError:
        return None


@st.fragment(run_every=60)
def close_status(stamp):
    """Only watch the deployed files. No market API calls from viewers."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from dashboard_quality import saved
    if st.session_state.get('portal_snapshot'):
        return
    from scripts.collect_signal_close import target_day
    from scripts.kis_quotes import market_window
    clock = datetime.now(ZoneInfo('Asia/Seoul'))
    from scripts.kis_close import broker_day
    target = broker_day(clock)
    # Retry late, dated broker bars while the official close is still pending.
    lagging = max(saved('krx_indices'),default='') < target
    state=(target,target_day(clock),market_window(clock),int(clock.timestamp()//600) if lagging else 0)
    if st.session_state.get('_market_clock',state)!=state:
        st.session_state['_market_clock']=state
        st.rerun()
    st.session_state['_market_clock']=state
    current = signal_stamp()
    if current and current != stamp:
        st.rerun()
    days = (max(saved('krx_indices'),default=None),max(saved('pulse_breadth'),default=None),
            saved('kr_flow').get('date'))
    if not all(days) or len(set(days)) != 1:
        st.caption('지수·시장 폭·TOP 200 기준일 확인 중')
    elif days[0] < target:
        st.caption(f'KRX {target} 마감 대기')


def market_signal():
    close_stamp = signal_stamp()
    if 'miner_signal_view' not in st.session_state:
        st.session_state.miner_signal_view = '종합'
    if st.session_state.miner_signal_view == '주도주 교체':
        st.session_state.miner_signal_view = '주도주 찾기'
    view = st.session_state.miner_signal_view
    if view != '종합':
        if st.button('←  시장 신호 종합으로 돌아가기', key='miner_signal_back'):
            st.session_state.miner_signal_view = '종합'
            st.rerun()
        note('상세 분석 · KRX 지수 일봉 · 연구용 자체 계산')

    if st.session_state.pop('refresh_indices',False):
        from dashboard_quality import _load
        _load.clear()
        load_signal_data.clear()

    datasets, states, errors = {}, {}, {}
    with st.spinner('코스피·코스닥 가격 데이터를 불러오는 중...'):
        for name, ticker in SIGNAL_TICKERS.items():
            try:
                datasets[name] = load_signal_data(ticker)
                states[name] = signal_snapshot(datasets[name])
            except Exception as exc:
                errors[name] = str(exc)
    for name, msg in errors.items():
        st.warning(f'{name}: 조회 실패 — {msg}')

    # Gate every user-facing DD/FTD signal on the same independent audit.
    from market_signal_qa import assess_market_signal
    quality_reports = {}  # miner independent QA gate
    for name, frame in datasets.items():
        try:
            quality_reports[name] = assess_market_signal(frame, oneil_market_state)
        except Exception as exc:
            quality_reports[name] = {'status': 'withheld', 'reason': f'독립검산 오류 ({type(exc).__name__})'}

    if view == '종합':
        gate_shown=False
        try:
            import action_gate as _gate
            __import__('importlib').reload(_gate)
            _gate.render_action_gate()
            gate_shown=True
        except Exception as exc:
            st.caption(f'행동 게이트 표시 보류 · {type(exc).__name__}')
        import kis_ui as _kis_ui
        if not hasattr(_kis_ui, 'live_pair_snapshot'):
            _il0 = __import__('importlib'); _il0.reload(_kis_ui)
        from kis_ui import render as render_kis, config as kis_config, granted
        from scripts.kis_quotes import market_window
        import importlib as _il
        import index_cards_ui as _ic
        _il.reload(_ic)
        # Streamlit can retain modules from the previous deployment.
        import inspect, market_regime, market_regime_ui
        if 'preview' not in inspect.signature(market_regime.classify_environment).parameters:
            _il.reload(market_regime)
        if ('show_card' not in inspect.signature(market_regime_ui.render_market_environment_compact).parameters
                or getattr(market_regime_ui,'classify_environment',None) is not market_regime.classify_environment):
            _il.reload(market_regime_ui)
        live_pair, settled = _ic.live_pair, _ic.settled
        quote_config=kis_config()
        intraday=market_window(datetime.now(KST)) and not st.session_state.get('portal_snapshot')
        paired=intraday and granted(quote_config)
        preview_day=None
        if quote_config:
            if not paired and (market_window(datetime.now(KST)) or quote_config[2] is not None):
                render_kis()
            if not st.session_state.get('portal_snapshot'):
                from dashboard_quality import saved
                from scripts.collect_signal_close import target_day
                close_day=max(saved('krx_indices'),default='—')
                expected=target_day(datetime.now(KST))
        from market_watch_ui import render as render_watch
        with st.container():
            headline=st.container()
            gauge_states=states
            preview_risk=False
            # 한투 잠정 수치를 지수 카드에 통합해 '한투 잠정'으로만 표시한다.
            preview=None
            if not paired and quote_config and not st.session_state.get('portal_snapshot'):
                import importlib
                import scripts.kis_activity as _ka
                importlib.reload(_ka)
                import close_preview_ui
                importlib.reload(close_preview_ui)
                show_close_preview, risk_preview = close_preview_ui.render, close_preview_ui.risk_preview
                preview=show_close_preview(signal_snapshot,oneil_market_state,integrated=True)
            if preview and all(c and len(c)>2 for c in preview[1]):
                preview_day,cards,cfg,merged,raw=preview
                p_states={m:c[0] for m,c in zip(('KOSPI','KOSDAQ'),cards)}
                p_audits={m:c[1] for m,c in zip(('KOSPI','KOSDAQ'),cards)}
                p_frames={m:c[2] for m,c in zip(('KOSPI','KOSDAQ'),cards)}
                from scripts.kis_breadth import adr_preview
                width={**saved('pulse_breadth'),preview_day:st.session_state.get('_preview_counts')}
                with headline:
                    from market_regime_ui import render_market_environment_compact
                    try:
                        render_market_environment_compact(p_states,p_frames,oneil_market_state,p_audits,
                            preview=True,adr=adr_preview(merged,width,preview_day),show_card=not gate_shown)
                    except Exception:
                        # Preview must never blank the environment card.
                        render_market_environment_compact(states,datasets,oneil_market_state,quality_reports,show_card=not gate_shown)
                gauge_states=p_states
                _tag='한투 잠정 '+preview_day[5:]
                try:
                    _snap,_issue=_kis_ui.live_pair_snapshot()
                    if _snap and _snap.sessions and _snap.sessions[-1]==preview_day:
                        _tag=f'한투 라이브 · {preview_day[5:]} · {_snap.received:%H:%M:%S} 수신'
                except Exception:
                    pass
                settled(p_states,p_frames,p_audits,tag=_tag,counts=st.session_state.get('_preview_counts'),intraday=st.session_state.get('_preview_intraday'))
                try:
                    with st.container(border=True):
                        preview_risk=risk_preview(cfg,preview_day,merged,raw,[(c[0],c[1]) for c in cards])
                except Exception as exc:
                    st.caption(f'잠정 위험 점검 표시 대기 · {type(exc).__name__}')
            else:
                with headline:
                    from market_regime_ui import render_market_environment_compact
                    render_market_environment_compact(states,datasets,oneil_market_state,quality_reports,show_card=not gate_shown)
                if not paired:
                    if quote_config:
                        # Index cards are KIS-only: show the last received
                        # KIS snapshot (persisted across sessions) while
                        # the close lookup runs, never the KRX close.
                        _snap,_issue=_kis_ui.live_pair_snapshot()
                        _ic.last_tiles(_snap,_issue)
                    else:
                        settled(states,datasets,quality_reports)
        if paired:
            live_pair(states,datasets,quality_reports)
        if len(gauge_states) == 2 and len({s['date'] for s in gauge_states.values()})==1:
            fulfilled = sum(sum(bool(x) for x in s['flags']) for s in gauge_states.values())
            score = round(100 * fulfilled / 8)
            zone = ('매우 약세' if score <= 20 else '약세' if score <= 40 else
                    '중립' if score <= 60 else '양호' if score <= 80 else '강세')
            desk.price_gauge(score,zone,fulfilled)
        close_status(close_stamp)
        if not quote_config:
            render_kis()
        # 급락 위험·하락 전환을 신호등 한 줄로 요약, 상세는 접어둔다.
        try:
            from scripts.market_watch import evaluate as _eval
            from dashboard_quality import saved as _saved
            from datetime import datetime as _dt
            from zoneinfo import ZoneInfo as _ZI
            _day=_saved('kr_flow').get('date'); _today=_dt.now(_ZI('Asia/Seoul')).date()
            _lights=[]
            for _m in ('KOSPI','KOSDAQ'):
                try:
                    _r=_eval(_m,_saved('krx_indices'),_saved('pulse_breadth'),quality_reports.get(_m,{}),_day,_today)
                    _dot={'급락 발생':'🔴','경계':'🔴','주의':'🟠'}.get(_r['level'],'🟢')
                    _lights.append(f"{_dot} {_m} {_r['level']}")
                except Exception:
                    _lights.append(f"⚪ {_m} 판정 보류")
            if not preview_risk:st.markdown('**급락 위험 · KRX**　'+'　·　'.join(_lights))
        except Exception:
            pass
        with st.expander('급락 위험 · 하락 전환 상세'):
            render_watch(quality_reports)
            from downturn_ui import render as render_downturn
            render_downturn(quality_reports)
        sources, details, overview = st.tabs(['수급·자금', '상세 분석', '추세·쏠림'])
        with overview:
            note('가격 추세는 지수 카드 아래 게이지를 보세요.')

            try:
                from pulse_ui import show_risk
                show_risk(datasets)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                st.warning(f'시장 쏠림 판정 보류 · {exc}')

        def dd_summary(name):
            q = quality_reports.get(name)
            if q is None or q.get('status') != 'verified':
                return '독립검증 보류'
            return f'{q["dd_count"]}회'

        def ftd_summary(name):
            q = quality_reports.get(name)
            if q is None or q.get('status') != 'verified':
                return '독립검증 보류'
            return f'{q["ftd"][5:].replace("-", "/")} 유효' if q['ftd'] else '유효 FTD 없음'

        with details:
            st.subheader('상세 분석')
            kp = states.get('KOSPI'); kq = states.get('KOSDAQ')
            cards = [
                ('시장 체력','시장 체력',
                 f'20일 수익률  코스피 {kp["return20"]:+.1f}% / 코스닥 {kq["return20"]:+.1f}%' if kp and kq else '지수 모멘텀 자료 조회 대기'),
                ('매도 압력','매도 압력 · DD',
                 f'최근 25거래일  코스피 {dd_summary("KOSPI")} / 코스닥 {dd_summary("KOSDAQ")}'),
                ('반등 확인','반등 확인 · FTD',
                 f'코스피 {ftd_summary("KOSPI")} / 코스닥 {ftd_summary("KOSDAQ")}'),
                ('증시 자금','증시 자금',
                 '예탁금 · 신용잔고 · 5/20일 오실레이터  |  일별 게시 자료'),
                ('외국인·기관 수급','외국인·기관 수급',
                 '한투 일별 현물·선물 · KRX CSV 대조'),
                ('추세 차트','시장 추세 변화',
                 '코스피·코스닥 가격 / MA20·MA50·MA200 차트'),
            ]
            for i in range(0, len(cards), 3):
                cols = st.columns(3, gap='small')
                for col, (id_, title, description) in zip(cols, cards[i:i+3]):
                    with col:
                        label = f'**{title}　↗**'
                        if id_ in ('시장 체력','매도 압력','반등 확인') or show_notes():
                            label += f'  \n{description}'
                        if st.button(label,
                                     key=f'miner_card_{i}_{id_}', use_container_width=True):
                            st.session_state.miner_signal_view = id_
                            st.rerun()
            from rotation_ui import buttons as rotation_buttons
            rotation_buttons()
            from sector_ui import buttons as sector_buttons
            sector_buttons()
            note('가격과 거래량 기반의 참고 지표입니다. 예탁금과 신용잔고는 게시일에 따라 지연될 수 있습니다.')
        with sources:
            from market_brief_ui import foreign_summary
            foreign_summary()
            with st.expander('용어 풀이 · ADR / DD / FTD / RS / DI'):
                    st.markdown(
                        '- **ADR20**: 최근 20일 상승 종목 수 ÷ 하락 종목 수 × 100. 100% 위면 오르는 종목이 더 많다는 뜻입니다.\n'
                        '- **DD (분산일)**: 지수가 거래량을 동반해 크게 빠진 날. 기관 매도 신호로 봅니다.\n'
                        '- **FTD (팔로스루데이)**: 조정 뒤 반등이 진짜인지 확인하는 날. 지수 1% 이상 상승 + 거래량 증가가 조건입니다.\n'
                        '- **RS**: 지수 대비 상대강도. 높을수록 시장보다 강하게 오른 종목입니다.\n'
                        '- **DI**: 종목 발굴에서 쓰는 자체 선별 지표입니다.')
            try:
                from market_signal_summary import render_market_signal_integrity
                render_market_signal_integrity(states, datasets, oneil_market_state)
            except Exception as exc:
                st.warning('시장 근거판 표시 오류 · 위의 시장신호 요약은 계속 이용할 수 있습니다.')
                st.caption(f'근거판 오류 유형: {type(exc).__name__} · 운영 로그에서 원인을 확인하세요.')
        return

    # 2) 위의 카드에서 진입하는 상세 화면: 기본 페이지에는 펼치지 않음
    st.markdown(f'### {view} · 상세 분석')
    if view == '업종별 순환매':
        from sector_ui import render as show_sectors
        show_sectors()
        return
    if view == '주도주 찾기':
        from rotation_ui import render as show_rotation
        show_rotation()
        return
    if view == '시장 체력':
        note('현재 연결된 값은 지수 가격 기반입니다. 시장 전체 종목 폭 지표와 다릅니다.')
        fields = [('return20','최근 20거래일','%'),('return60','최근 60거래일','%'),
                  ('drawdown52','252거래일 최고 종가 대비','%'),('rsi','RSI (14일)','')]
        for name in SIGNAL_TICKERS:
            if name not in states:
                st.info(f'{name} · 지수 자료 대기')
                continue
            s = states[name]
            st.markdown(f'**{name}** · 기준일 {s["date"]:%Y-%m-%d}')
            cols = st.columns(4)
            for col, (key, title, unit) in zip(cols, fields):
                value = s[key]
                col.metric(title, '자료 부족' if pd.isna(value) else
                           f'{value:.1f}' if key == 'rsi' else f'{value:+.1f}{unit}')
            st.divider()

        from miner_breadth import show_market_breadth
        show_market_breadth()


    elif view == '매도 압력':
        note('유효 DD: 지수 -0.2% 이하 하락 + 거래량 증가. 최근 25거래일 내 발생하되 이후 종가 5% 회복 시 제외하는 자체 기준입니다.')
        verified_datasets = {}
        for name, df in datasets.items():
            q = quality_reports.get(name, {})
            if q.get('status') != 'verified':
                st.warning(f'{name}: DD 확정 보류 — {q.get("reason", "자료 부족")}')
                continue
            verified_datasets[name] = df
            dates = q['dd_dates']
            st.metric(f'{name} · 검증된 유효 DD (25거래일)', f'{q["dd_count"]}회')
            st.write('발생일: ' + (', '.join(dates) if dates else '없음'))
        note('자체 지수 가격·거래량 규칙을 독립 검산한 결과입니다. 공식 IBD DD 및 기관 순매도 금액과 다릅니다.')

        from miner_dd_audit import show_dd_audit
        if verified_datasets:
            show_dd_audit(verified_datasets, dd_days)
        else:
            note('독립검산에 통과한 지수만 발생·소멸 근거표를 표시합니다.')

    elif view == '반등 확인':
        note('FTD: 조정 후 Day 1부터 4거래일째 이후 지수 1% 이상 상승과 거래량 증가를 확인하는 광부 자체 유효 신호입니다.')
        verified_datasets = {}
        for name, df in datasets.items():
            q = quality_reports.get(name, {})
            if q.get('status') != 'verified':
                st.warning(f'{name}: FTD 확정 보류 — {q.get("reason", "자료 부족")}')
                continue
            verified_datasets[name] = df
            if q['ftd'] is None:
                st.info(f'{name}: 현재 유효 FTD 없음 (독립검산 완료)')
            else:
                st.success(f'{name}: 검증된 현재 유효 FTD 발생일 {q["ftd"]}')
        note('공식 William O’Neil / IBD 신호가 아니며 추세 반전이나 투자 수익을 보장하지 않습니다.')

        from miner_ftd_audit import show_ftd_audit
        if verified_datasets:
            show_ftd_audit(verified_datasets, oneil_market_state)
        else:
            note('독립검산에 통과한 지수만 FTD 근거표를 표시합니다.')

    elif view == '추세 차트':
        name = st.radio('지수 선택', list(SIGNAL_TICKERS), horizontal=True, key='miner_v31_chart_name')
        if name not in datasets:
            st.info('지수 자료 조회 대기')
        else:
            df = datasets[name]
            import plotly.graph_objects as go
            fig = go.Figure()
            for key, label, color in [('Close','지수','#dceffb'),('MA20','MA20','#4ad0e2'),
                                      ('MA50','MA50','#e5a75d'),('MA200','MA200','#d68ca9')]:
                fig.add_trace(go.Scatter(x=df.index[-180:], y=df[key].iloc[-180:],
                                         name=label, line=dict(color=color,width=2 if key=='Close' else 1.5)))
            fig.update_layout(height=440, margin=dict(l=5,r=5,t=15,b=15),
                              hovermode='x unified', legend=dict(orientation='h',y=-.15),xaxis=dict(autorange=True),yaxis=dict(autorange=True),
                              paper_bgcolor='#101a28',plot_bgcolor='#101a28',
                              font=dict(color='#dae8f5'))
            st.plotly_chart(fig, use_container_width=True,config={'scrollZoom':False,'displayModeBar':False})
            st.caption(f'{name} · 기준 {df.index[-1]:%Y-%m-%d} · KRX 일별시세')

    elif view == '증시 자금':
        from kofia_liquidity_ui import render_kofia_liquidity
        render_kofia_liquidity()

    elif view == '외국인·기관 수급':
        from kis_activity_ui import flows as kis_flows
        kis_flows()
        from dashboard_quality import saved
        from krx_market_ui import show_market_import,show_market_values
        from flow_pages import csv_panel,show_flow_signals
        day=saved('kr_flow').get('date')
        if day:
            from krx_connect_ui import connections
            connections(saved('kr_flow'))
            show_market_import(day)
            show_market_values(day)
        csv_panel()
        if st.session_state.get('krx_import'):
            show_flow_signals()
        else:
            note('시장 전체 거래실적과 TOP200 종목별 순매수는 별도로 불러올 수 있습니다.')
        note('장중 잠정 수급은 보류 중입니다. 일별 확정/게시 데이터와 장중 추정치를 섞지 않습니다.', short='장중 잠정 수급 보류')

    with st.expander('🔎 신호 계산 근거 · 한계'):
        st.markdown('''**단기 신호**: 종가 > MA20, MA20 > MA50 (2개 중 0/1/2 충족 = 경계/중립/양호).  
**장기 신호**: 종가 > MA200, MA50 > MA200 (동일 방식).  
**시장 게이지**: 코스피·코스닥 각각 4개, 총 8개 추세 조건을 동일 가중치로 합산. 추천 주식 비중 아님.  
**DD**: 지수 -0.2% 이하 하락 + 거래량 증가 후 최근 25거래일 내 유지되고 종가 5% 반등으로 소멸하지 않은 건수. 기관 순매도액이 아님.  
**FTD**: 조정 후 랠리 Day 1을 기록하고 기준 저점을 유지한 상태에서 4거래일차 이후 지수 1% 이상 상승과 전일 대비 거래량 증가를 확인합니다. 조정 진입·상승 압박·추세 실패는 자체 판정이며 IBD 공식 시장 상태와 다릅니다.''')


import plotly.io as pio
pio.templates.default = "plotly_dark"

# ============================================================
# WILLIAM O'NEIL / IBD - 공개 정량 규칙 기반 DD / FTD 엔진
# KOSPI·KOSDAQ 적용용. IBD 공식 제공 판정값은 아님.
# ============================================================

ONEIL_FTD_MIN_GAIN = 0.0125

# 조정 국면을 자동 식별하기 위한 보조 가정
# -8%는 IBD의 유일한 공식 조정 기준이 아님
ONEIL_CORRECTION = 0.08


def _oneil_prepare(df):
    c = pd.to_numeric(df['Close'], errors='coerce')
    v = pd.to_numeric(df['Volume'], errors='coerce')
    l = pd.to_numeric(df['Low'], errors='coerce')

    if (
        len(df) < 125
        or c.tail(27).isna().any()
        or v.tail(27).isna().any()
        or l.tail(27).isna().any()
        or (v.tail(27) <= 0).any()
    ):
        return None

    return c, v, l


def dd_days(df):
    """
    Distribution Day:
    1. 지수 전일 대비 -0.2% 이상 하락
    2. 거래량 전일보다 증가
    3. 최근 25거래일 내 발생
    4. 이후 DD 종가 대비 5% 상승 시 집계 제외
    """
    ready = _oneil_prepare(df)

    if ready is None:
        return None

    close, volume, low = ready
    active = []

    for i in range(max(1, len(df) - 25), len(df)):

        decline = (
            close.iloc[i] / close.iloc[i - 1] - 1
        )

        is_distribution = (
            decline <= -0.002
            and volume.iloc[i] > volume.iloc[i - 1]
        )

        if not is_distribution:
            continue

        # 이후 5% 상승을 달성한 DD는 더 이상 집계하지 않음
        recovered = (
            close.iloc[i + 1:]
            >= close.iloc[i] * 1.05
        ).any()

        if not recovered:
            active.append(df.index[i])

    return active


def ftd_candidate(df):
    """
    Follow-Through Day:
    1. 조정 국면에서 반등 시도 1일차 확인
    2. 반등 시도 저점 유지
    3. 랠리 시도 4거래일차 이후
    4. 지수 +1.25% 이상 상승
    5. 거래량 전일보다 증가
    6. 이후 랠리 기준 저점 이탈 시 무효

    참고:
    조정 국면 -8% 및 최근 10일 저점 탐색은
    한국 지수 적용을 위한 자동 판정 보조 규칙.
    """
    ready = _oneil_prepare(df)

    if ready is None:
        return None

    close, volume, low = ready
    n = len(df)
    found = []

    for day1 in range(max(121, n - 120), n - 3):

        # 랠리 시도 1일차: 전일보다 높은 종가
        if close.iloc[day1] <= close.iloc[day1 - 1]:
            continue

        # 직전 저점이 최근 10거래일 저점인지 확인
        if (
            pd.isna(low.iloc[day1 - 1])
            or pd.isna(low.iloc[day1])
            or low.iloc[day1 - 1]
            > low.iloc[day1 - 11:day1].min()
        ):
            continue

        # 선행 조정 국면 확인
        prior_peak = close.iloc[
            day1 - 121:day1
        ].max()

        if not (
            prior_peak > 0
            and low.iloc[day1 - 1]
            <= prior_peak * (1 - ONEIL_CORRECTION)
        ):
            continue

        # 랠리 시도가 지켜야 할 기준 저점
        rally_low = min(
            float(low.iloc[day1 - 1]),
            float(low.iloc[day1])
        )

        if not pd.notna(rally_low):
            continue

        # day1+3 = 랠리 시도 4일차
        for day in range(day1 + 1, n):

            # 저점 이탈: 해당 랠리 시도 무효
            if (
                not pd.notna(low.iloc[day])
                or low.iloc[day] < rally_low
            ):
                break

            if day < day1 + 3:
                continue

            # 거래량 자료가 정상인지 확인
            if not (
                pd.notna(volume.iloc[day])
                and pd.notna(volume.iloc[day - 1])
                and volume.iloc[day] > 0
                and volume.iloc[day - 1] > 0
            ):
                continue

            gain = (
                close.iloc[day]
                / close.iloc[day - 1]
                - 1
            )

            is_ftd = (
                gain >= ONEIL_FTD_MIN_GAIN
                and volume.iloc[day] > volume.iloc[day - 1]
                and close.iloc[day] > close.iloc[day1]
            )

            if is_ftd:

                # FTD 이후 랠리 저점을 이탈했는지 확인
                invalidated = (
                    low.iloc[day + 1:].dropna()
                    < rally_low
                ).any()

                if invalidated:
                    break

                # 기존 대시보드의 최근 25거래일 표시 유지
                if n - 1 - day <= 25:
                    found.append(df.index[day])

                break

    return max(found) if found else None
# ============================================================
# 광부 투자터미널 | IBD 공개 규칙 기반 시장 상태 엔진
# 붙여넣기 위치: app.py의 `from flow_pages import cashflow` 바로 위
# 기존 함수들은 새 정의로 덮어쓰며, 기존 8개 메뉴는 유지
# ============================================================

ONEIL_FTD_GAIN = 0.01  # 2026 IBD 공개 교육자료: 대체로 1% 이상 + 거래량 증가


def signal_volume_ok(df):
    """지수 거래량이 유효한지 검사. 0/NaN이면 FTD/DD 확정 금지."""
    needed = {'Close', 'Low', 'Volume'}
    if not needed.issubset(df.columns) or len(df) < 205:
        return False
    recent = df[['Close', 'Low', 'Volume']].tail(260).apply(
        pd.to_numeric, errors='coerce'
    )
    return bool(recent.notna().all().all() and
                (recent[['Close', 'Low', 'Volume']] > 0).all().all())


def _oneil_dd_asof(close, volume, i):
    """i일 현재 유효한 DD: -0.2%, 거래량 증가, 25일 경과/5% 회복 시 제외."""
    days = []
    for j in range(max(1, i - 24), i + 1):
        if (close[j] <= close[j - 1] * 0.998 and
                volume[j] > volume[j - 1]):
            if j == i or not (close[j + 1:i + 1] >= close[j] * 1.05).any():
                days.append(j)
    return days


def oneil_market_state(df):
    """
    공개 정량 규칙: Day1 상승마감, 저점 유지, Day4+ 1%+ 거래량 증가,
    DD -0.2%/거래량 증가, 25거래일/5% 상승 소멸.
    자체 규칙(IBD 공식 아님): 조정 진입/상승 압박/추세 실패 판정.
    """
    empty = dict(status='판정 보류', day1=None, rally_days=0, ftd=None,
                 dd=[], reason='지수 가격·거래량 데이터가 부족합니다.', events=[])
    if not signal_volume_ok(df):
        return empty

    df = df.sort_index()
    close = pd.to_numeric(df['Close']).to_numpy(dtype=float)
    low = pd.to_numeric(df['Low']).to_numpy(dtype=float)
    volume = pd.to_numeric(df['Volume']).to_numpy(dtype=float)
    ma50 = pd.Series(close).rolling(50).mean().to_numpy()
    dates = df.index
    start = max(50, len(df) - 260)
    state = '관찰'
    day1 = None
    rally_low = None
    ftd = None
    events = []
    reason = '조정 진입 조건을 감시 중입니다.'

    for i in range(start, len(df)):
        dd = _oneil_dd_asof(close, volume, i)
        below50_2 = (close[i] < ma50[i] and
                     close[i - 1] < ma50[i - 1])
        below50_3 = (below50_2 and
                     close[i - 2] < ma50[i - 2])

        if state == '관찰':
            # 자체 조정 진입 기준: 50일선 아래 이틀 연속 마감.
            if below50_2:
                state = '조정'
                reason = '50일선 아래 2거래일 마감(광부 자체 조정 기준)'
                events.append((dates[i], '조정 진입', reason))
            continue

        if state == '조정':
            # IBD 공개 원칙의 명확한 부분만 자동화: 첫 상승마감 = Day 1.
            # 하락했지만 고가 부근 마감한 예외는 판정하지 않음.
            if close[i] > close[i - 1]:
                day1 = i
                rally_low = low[i]
                ftd = None
                state = '랠리 시도'
                reason = '상승마감으로 랠리 시도 1일차 시작'
                events.append((dates[i], 'Day 1', reason))
            continue

        if state == '랠리 시도':
            if low[i] < rally_low:
                state = '조정'
                day1, rally_low, ftd = None, None, None
                reason = 'Day 1 기준 저점 이탈 → 랠리 시도 실패'
                events.append((dates[i], '랠리 실패', reason))
                continue

            day_number = i - day1 + 1
            gain = close[i] / close[i - 1] - 1
            if (day_number >= 4 and gain >= ONEIL_FTD_GAIN
                    and volume[i] > volume[i - 1]):

                ftd = i
                state = '상승 확인'
                reason = f'Day {day_number}: +{gain * 100:.2f}%, 거래량 증가'
                events.append((dates[i], 'FTD', reason))
            else:
                reason = f'랠리 시도 Day {day_number}, FTD 확인 대기'
            continue

        # FTD 이후 시장 상태 추적
        if state in ('상승 확인', '상승 압박'):
            if low[i] < rally_low and below50_2:
                state = '조정'
                day1, rally_low, ftd = None, None, None
                reason = 'FTD 랠리 저점 이탈 + 50일선 하회(광부 자체 판정)'
                events.append((dates[i], '추세 실패', reason))

            elif state == '상승 압박' and below50_3 and len(dd) >= 4:
                state = '조정'
                day1, rally_low, ftd = None, None, None
                reason = '50일선 3일 하회 + DD 4회 이상(광부 자체 판정)'
                events.append((dates[i], '조정 재진입', reason))

            elif len(dd) >= 3 or below50_2:
                if state != '상승 압박':
                    events.append((
                        dates[i], '상승 압박',
                        f'DD {len(dd)}회 또는 50일선 2일 하회'
                    ))
                state = '상승 압박'
                reason = f'DD {len(dd)}회 / 50일선 2일 하회 여부: {below50_2}'

            elif close[i] > ma50[i] and len(dd) <= 2:
                if state == '상승 압박':
                    events.append((dates[i], '상승 회복', 'DD 감소·50일선 회복'))
                state = '상승 확인'
                reason = f'FTD 이후 50일선 위, 유효 DD {len(dd)}회'

    dd = _oneil_dd_asof(close, volume, len(df) - 1)

    return dict(
        status=state,
        day1=dates[day1] if day1 is not None else None,
        rally_days=(len(df) - day1) if state == '랠리 시도' else 0,
        ftd=dates[ftd] if ftd is not None else None,
        dd=[dates[j] for j in dd],
        reason=reason,
        events=events[-30:]
    )


def dd_days(df):
    state = oneil_market_state(df)
    return None if state['status'] == '판정 보류' else state['dd']


def ftd_candidate(df):
    state = oneil_market_state(df)
    if state['status'] in ('상승 확인', '상승 압박'):
        return state['ftd']
    return None


from miner_volume import install as install_market_volume
load_signal_data, signal_volume_ok, oneil_market_state = install_market_volume(
    load_signal_data, oneil_market_state
)

import flow_pages as _flow_pages

def sectors():
    import sector_ui
    _reload_if_changed(sector_ui)
    sector_ui.render()

def rotation():
    try:
        from action_gate import render_risk_banner
        render_risk_banner('주도주 찾기')
    except Exception:
        pass
    import rotation_ui
    _reload_if_changed(rotation_ui)
    rotation_ui.render()

def cashflow():
    _reload_if_changed(_flow_pages)
    _flow_pages.cashflow()

def top200():
    _reload_if_changed(_flow_pages)
    code=_flow_pages.top200()
    if code:
        st.session_state['study_request']=code
        st.switch_page(pages[9])


pages=[
    st.Page(market_signal,title='시장 신호',icon=':material/monitoring:',default=True),
    st.Page('pages/1_광부_종합상황판.py',title='상황판',icon=':material/public:'),
    st.Page(report,title='리포트',icon=':material/summarize:'),
    st.Page(cashflow,title='자금 흐름',icon=':material/swap_horiz:'),
    st.Page(etfs,title='ETF',icon=':material/layers:'),
    st.Page(sectors,title='업종 순환매',icon=':material/cycle:'),
    st.Page(top200,title='TOP 200',icon=':material/leaderboard:'),
    st.Page(candidates,title='종목 발굴',icon=':material/filter_alt:'),
    st.Page(rotation,title='주도주 찾기',icon=':material/swap_vert:'),
    st.Page(individual,title='종목 분석',icon=':material/search:'),
    st.Page('pages/2_계좌방어_리스크레이더.py' if os.path.exists('pages/2_계좌방어_리스크레이더.py') else lambda: placeholder('🛡️ 계좌 방어','계좌 방어 파일을 pages 폴더에 넣으면 활성화됩니다.',['포트폴리오 MDD·집중도·상관관계 분석']),title='계좌 방어',icon=':material/shield:'),
    st.Page(research,title='연구실',icon=':material/science:'),
]

groups={'오늘':pages[:3],'시장':pages[3:6],'종목':pages[6:10],'전략':pages[10:]}
nav=st.navigation(groups,position='sidebar',expanded=True)
from portal_ui import sync as _sync_portal
_sync_portal()
from dashboard_quality import saved as _saved
from krx_connect_ui import sync as _sync
_sync(_saved('kr_flow'))
if st.session_state.get('_last_section')!=nav.title:
    if nav.title=='시장 신호':
        st.session_state['miner_signal_view']='종합'
    if nav.title=='상황판':
        st.session_state['miner_overview_page']='home'
    st.session_state['_last_section']=nav.title
if not st.get_option('client.showSidebarNavigation'):
    with st.sidebar:
        for group, links in groups.items():
            st.caption(group)
            for item in links:
                st.page_link(item,label=item.title,icon=item.icon,width='stretch')
desk.header(nav,groups)
# Preserve screening context across the native page navigation.
for _key in ('topmarket','miner_top200_search','miner_top200_class','miner_flow_sort',
             'earnings_screen','top_columns','scan_mode','scan_market','scan_rs','scan_adx',
             'scan_cap','scan_query','scan_view','scan_margin','scan_dual','scan_positive',
             'scan_columns','etf_query','etf_exclude','etf_exclude_kr','etf_exclude_us','etf_exclude_bond','etf_exclude_misc','etf_order'):
    if _key in st.session_state:
        st.session_state[_key] = st.session_state[_key]
nav.run()
st.caption('기준일 오래된 자료는 자료 점검에서 확인하세요.')
st.caption('본 화면은 투자 권유가 아닌 정보 제공·연구용입니다. 데이터는 지연되거나 오류가 있을 수 있으며, 투자 판단과 책임은 본인에게 있습니다.')
