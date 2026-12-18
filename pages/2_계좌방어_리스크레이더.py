"""광부 투자터미널: 계좌 방어 레이더 / 종목명 검색 지원."""
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dashboard_notes import note
import yfinance as yf

from defense_ui import control, history, historical_prices, gap_table

st.caption('수동 입력 · 계좌번호와 인증정보는 입력하지 마세요.')
try:
    from action_gate import render_cash_default
    render_cash_default()
except Exception as _exc:
    st.caption(f'시장 연동 권장 현금 표시 보류 · {type(_exc).__name__}')

KNOWN = {
    '삼성전자': '005930.KS', '삼성전자우': '005935.KS',
    'SK하이닉스': '000660.KS', '하이닉스': '000660.KS',
    '삼성전기': '009150.KS', '두산': '000150.KS',
    '네이버': '035420.KS', 'NAVER': '035420.KS',
    '현대차': '005380.KS', '기아': '000270.KS',
    'LG에너지솔루션': '373220.KS', '현금': 'CASH', 'CASH': 'CASH',
}

def normalize(value):
    return re.sub(r'\s+', '', str(value).strip()).casefold()

@st.cache_data(ttl=3600)
def stock_catalog():
    catalog = {normalize(name): {(name, ticker)} for name, ticker in KNOWN.items()}
    code_map = {}
    file = Path(__file__).resolve().parents[1] / 'data' / 'kr_flow.json'
    if file.exists():
        try:
            for item in json.loads(file.read_text(encoding='utf-8')).get('top200', []):
                code = str(item.get('ticker', '')).zfill(6)
                market = item.get('market')
                name = str(item.get('name', '')).strip()
                if re.fullmatch(r'[0-9]{4}[0-9A-Z][0-9]', code) and market in ('KOSPI', 'KOSDAQ') and name:
                    ticker = code + ('.KS' if market == 'KOSPI' else '.KQ')
                    catalog.setdefault(normalize(name), set()).add((name, ticker))
                    code_map[code] = ticker
        except (OSError, ValueError, TypeError):
            pass
    for name, ticker in KNOWN.items():
        if re.fullmatch(r'[0-9]{4}[0-9A-Z][0-9]\.(KS|KQ)', ticker):
            code_map.setdefault(ticker[:6], ticker)
    try:
        directory=file.parent
        markets=json.loads((directory/'kr_defense.json').read_text(encoding='utf-8'))['markets']
        names=json.loads((directory/'kr_themes.json').read_text(encoding='utf-8'))['names']
        for code,m in markets.items():
            if m in ('KOSPI','KOSDAQ'):
                ticker=code+('.KS' if m=='KOSPI' else '.KQ')
                code_map.setdefault(code,ticker)
                if code in names:
                    catalog.setdefault(normalize(names[code]),set()).add((names[code],ticker))
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        pass
    return catalog, code_map

def resolve_stock(raw, catalog, code_map):
    raw = str(raw).strip()
    if not raw:
        return None, '빈 종목명이 있습니다.'
    key = normalize(raw)
    if key in catalog:
        tickers = {ticker for _, ticker in catalog[key]}
        if len(tickers) == 1:
            return next(iter(tickers)), None
        return None, f'{raw}: 같은 이름의 종목이 여러 개입니다. 코드를 입력해 주세요.'
    if re.fullmatch(r'[0-9]{4}[0-9A-Z][0-9]\.(KS|KQ)', raw, flags=re.I):
        return raw.upper(), None
    if re.fullmatch(r'[0-9]{4}[0-9A-Z][0-9]', raw):
        if raw in code_map:
            return code_map[raw], None
        return None, f'{raw}: 시장 구분이 필요합니다. .KS 또는 .KQ를 붙여 주세요.'
    partial = [(n, t) for name, matches in catalog.items() if key in name for n, t in matches]
    unique = {t for _, t in partial}
    if len(unique) == 1:
        return next(iter(unique)), None
    if partial:
        examples = ', '.join(f'{n} ({t})' for n, t in sorted(set(partial))[:5])
        return None, f'{raw}: 검색 후보가 여러 개입니다. {examples}'
    if re.fullmatch(r'[A-Za-z][A-Za-z0-9.\-]{0,11}', raw):
        return raw.upper(), None
    return None, f'{raw}: 종목명을 찾지 못했습니다. 정확한 종목명 또는 티커로 입력해 주세요.'

DEFAULT = pd.DataFrame([
    {'종목': '삼성전자', '비중(%)': 25.0},
    {'종목': 'SK하이닉스', '비중(%)': 25.0},
    {'종목': '삼성전기', '비중(%)': 25.0},
    {'종목': '두산', '비중(%)': 25.0},
])
def reset():
    for key in list(st.session_state):
        if key.startswith('guard_'):
            del st.session_state[key]


# An invalid intermediate weight must not erase the user's account/limit inputs.
# Non-widget keys survive Streamlit widget cleanup on page switches.
keep=('guard_equity','guard_peak','guard_loan','guard_daily','guard_dd',
      'guard_gap','guard_semi','guard_session','guard_use_gap','guard_focus')
prefs=st.session_state.setdefault('guard_prefs',{})
for key in keep:
    if key in st.session_state:
        prefs[key]=st.session_state[key]
    elif key in prefs:
        st.session_state[key]=prefs[key]
if 'guard_positions' not in st.session_state:
    st.session_state['guard_initial']=st.session_state.get('guard_table',DEFAULT)

summary=st.container(key='guard_summary')
with st.expander('보유 종목과 비중 입력', expanded=False):
    st.caption('네 종목과 25%씩은 예시입니다. 주식과 현금의 합계를 총자산 기준 100%로 입력하세요. 현금은 현금 또는 CASH를 입력하세요.')
    portfolio = st.data_editor(
        st.session_state['guard_initial'], num_rows='dynamic', width='stretch', hide_index=True,
        column_config={
            '종목': st.column_config.TextColumn('종목명 또는 티커', required=True),
            '비중(%)': st.column_config.NumberColumn('비중(%)', min_value=0.0, max_value=100.0, step=0.1),
        }, key='guard_positions')
    st.session_state['guard_table']=portfolio.copy()
    st.caption('같은 접속에서 메뉴를 이동해도 입력값을 유지합니다. 공용 기기에서는 사용 후 예시로 초기화하세요.')
    a,b=st.columns(2)
    a.button('예시로 초기화',key='reset_example',on_click=reset,width='stretch')
    refresh=b.button('시세 다시 읽기',width='stretch')

@st.cache_data(ttl=3600, show_spinner=False)
def get_prices(ticker, span):
    data = yf.download(ticker, period=span, auto_adjust=True, progress=False, threads=False)
    if data.empty:
        raise ValueError('시세 데이터가 없습니다')
    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)
    prices = pd.to_numeric(data['Close'], errors='coerce').dropna()
    prices.index = pd.DatetimeIndex(prices.index).tz_localize(None).normalize()
    return prices.loc[~prices.index.duplicated(keep='last')].sort_index()

if refresh:
    get_prices.clear()
    stock_catalog.clear()

try:
    df = portfolio.copy()
    df['종목'] = df['종목'].fillna('').astype(str).str.strip()
    df['비중(%)'] = pd.to_numeric(df['비중(%)'], errors='coerce')
    if ((df['종목']=='') & df['비중(%)'].fillna(0).ne(0) | (df['종목']!='') & df['비중(%)'].isna()).any():
        st.warning('종목과 비중을 모두 채우거나 빈 행을 삭제하세요.')
        st.stop()
    df = df[(df['종목'] != '') & df['비중(%)'].notna() & (df['비중(%)'] > 0)].copy()
    if df.empty:
        st.info('종목과 비중을 입력해 주세요.')
        st.stop()
    catalog, code_map = stock_catalog()
    resolved = [resolve_stock(raw, catalog, code_map) for raw in df['종목']]
    issues = [issue for _, issue in resolved if issue]
    if issues:
        st.error('종목 검색 오류: ' + ' / '.join(issues))
        st.stop()
    df['티커'] = [ticker for ticker, _ in resolved]
    if df['티커'].duplicated().any():
        st.error('같은 종목이 중복 입력되어 있습니다. 한 행으로 합쳐 주세요.')
        st.stop()
    total = float(df['비중(%)'].sum())
    if not np.isclose(total, 100, atol=1e-7, rtol=0):
        st.error(f'비중 합계가 {total:.2f}%입니다. 100%로 맞춰 주세요. 현금은 현금 또는 CASH로 입력할 수 있습니다.')
        st.stop()
    with summary:
        prefix='예시 포트폴리오' if portfolio.equals(DEFAULT) else '입력 포트폴리오'
        st.write(f'**{prefix}** · {len(df)}개 항목 · 합계 {total:g}%')
        names=[f'{row["종목"]} {row["비중(%)"]:g}%' for _,row in df.head(4).iterrows()]
        st.text('  ·  '.join(names)+(f' 외 {len(df)-4}개' if len(df)>4 else ''))
    tickers = [t for t in df['티커'] if t != 'CASH']
    weights = df.set_index('티커')['비중(%)'].div(total)
    display = dict(zip(df['티커'], df['종목']))
    if st.session_state.get('guard_tickers')!=tuple(tickers):
        st.session_state.pop('guard_focus',None)
        prefs.pop('guard_focus',None)
        st.session_state['guard_tickers']=tuple(tickers)
    snapshot=None
    reason=''
    if tickers:
        try:
            snapshot=history(weights.to_dict())
        except (KeyError,TypeError,ValueError,IndexError,AttributeError) as why:
            reason=str(why) if isinstance(why,ValueError) else '자료 확인 필요'
    scenario,study_tab,past=st.tabs(['손실·현금 비중','백테스트','과거 성과'])
    with scenario:
        equity,loan,warning_limit,cap=control(weights.to_dict(),display,snapshot)
    if not tickers:
        for panel in (scenario,study_tab,past):
            panel.info('현금 100% 구성입니다. 주식 가격 하락에 따른 손실은 0원입니다.')
        st.stop()
    if snapshot:
        from vol_cash_ui import render as vol_study
        with study_tab:
            try:
                vol_study(weights.to_dict(),loan)
            except (ArithmeticError,ValueError,TypeError,KeyError,IndexError):
                st.warning('백테스트 보류 · 변동성 이력과 선택한 비중을 확인하세요.')
        with scenario:
            gap_table(snapshot,weights.to_dict(),equity,loan,cap)
    else:
        scenario.info('시가 비교 보류 · '+reason+' · 누락된 종목의 비중을 다른 종목에 배분하지 않습니다.')
        study_tab.info('백테스트 보류 · '+reason)
    with past:
        st.subheader('과거 포트폴리오 분석')
        source=st.radio('시세 선택',['KRX','외부 장기 시세'],horizontal=True,key='guard_source')
        if source=='KRX':
            if not snapshot:
                note('KRX 시가·종가 공통 이력은 거래대금 TOP200과 관심 업종 표본 중심으로 제공합니다.')
                st.stop()
            benchmark=st.selectbox('비교 지수',['^KS11','^KQ11'],format_func=lambda x:'코스피' if x=='^KS11' else '코스닥',key='guard_bench')
            prices=historical_prices(snapshot,benchmark)
            note(f'KRX 일별 수익률 기준 · 공통 {len(prices)-1}거래일 · 과거 지표는 차입 효과를 제외한 총자산 기준입니다.', short=f'KRX · 공통 {len(prices)-1}거래일 · 총자산 기준')
        else:
            st.caption('기존 장기 분석 · Yahoo Finance에 종목 티커와 조회 기간을 전송합니다. 금액과 비중은 전송하지 않습니다. 환율과 시장별 시차는 반영하지 않습니다.')
            a,b=st.columns(2)
            benchmark=a.selectbox('비교 지수',['^KS11','^KQ11','^GSPC'],
                format_func=lambda x:{'^KS11':'KOSPI','^KQ11':'KOSDAQ','^GSPC':'S&P500'}[x],key='guard_old_bench')
            period=b.selectbox('분석 기간',['1y','2y','3y','5y'],index=1,key='guard_period')
            if not st.checkbox('외부 시세 조회 사용',key='guard_external'):
                st.stop()
            needed=list(dict.fromkeys(tickers+[benchmark]))
            series,errors={},[]
            with st.spinner('장기 시세를 조회합니다…'):
                for ticker in needed:
                    try:
                        series[ticker]=get_prices(ticker,period)
                    except Exception:
                        errors.append(ticker)
            if errors:
                st.warning('장기 비교 보류 · 조회 실패 종목 ' + ', '.join(errors))
                st.stop()
            prices=pd.concat(series,axis=1,join='inner').dropna()
            if len(prices)<65:
                st.warning('장기 분석의 공통 거래일이 65일 미만입니다.')
                st.stop()
        if len(prices)<21:
            st.info('공통 수익률이 20거래일 미만이라 과거 위험 요약을 보류합니다.')
            st.stop()
        if not np.isfinite(prices.to_numpy()).all() or (prices<=0).any().any():
            raise ValueError('0 이하 또는 유효하지 않은 가격이 있습니다.')
        returns = prices.pct_change(fill_method=None).dropna()
        portfolio_returns = sum(returns[t] * float(weights[t]) for t in tickers)
        initial=pd.Series([1.0],index=prices.index[:1])
        curve=pd.concat([initial,(1+portfolio_returns).cumprod()])
        benchmark_curve=pd.concat([initial,(1+returns[benchmark]).cumprod()])
        drawdown = curve / curve.cummax() - 1
        mdd = float(drawdown.min())
        annual_vol = float(portfolio_returns.std() * np.sqrt(252))
        invested=weights.loc[tickers]
        hhi = float(((invested/invested.sum()) ** 2).sum())
        latest_date = prices.index[-1].date()
        age = (pd.Timestamp.now(tz='Asia/Seoul').date() - latest_date).days

        note('과거 분석은 투자 비중을 매일 동일하게 조정한 가상 기록입니다. 실제 계좌의 고점과 손익은 반영하지 않습니다.')
        k = st.columns(5)
        k[0].metric('시세 기준일', str(latest_date))
        k[1].metric('과거 최대 낙폭 (MDD)', f'{mdd:.1%}')
        k[2].metric('연환산 변동성', f'{annual_vol:.1%}')
        k[3].metric('최대 종목 비중', f'{invested.max():.1%}')
        k[4].metric('투자분 HHI', f'{hhi:.3f}')
        note(f'가상 경로의 최근 낙폭 {drawdown.iloc[-1]:.2%} · 현금 {weights.get("CASH",0):.1%} · 최대 종목은 총자산 기준, HHI는 현금 제외 투자분의 비중 제곱합입니다.', short=f'가상 경로 최근 낙폭 {drawdown.iloc[-1]:.2%} · 현금 {weights.get("CASH",0):.1%}')
        if all(t.endswith(('.KS','.KQ')) for t in tickers):
            from dashboard_quality import portfolio_breadth
            portfolio_breadth(curve)
        if age > 3:
            st.warning(f'마지막 공통 시세가 {age}일 전입니다. 최신 판단에 사용하지 마세요.')
        if mdd <= -warning_limit / 100:
            st.caption('과거 가상 최대 낙폭이 설정한 고점 경고선에 도달한 적이 있습니다.')
        else:
            st.info('관측된 과거 MDD가 경고 이내입니다. 미래 손실 제한을 의미하지는 않습니다.')

        left, right = st.columns(2)
        with left:
            chart = go.Figure()
            chart.add_trace(go.Scatter(x=curve.index, y=curve, name='포트폴리오'))
            chart.add_trace(go.Scatter(x=benchmark_curve.index, y=benchmark_curve, name='비교 지수'))
            chart.update_layout(title='누적 가치 (초기값 1)',height=340,hovermode='x unified',
                                margin=dict(t=55,l=12,b=40,r=12),legend=dict(orientation='h',y=-.16))
            st.plotly_chart(chart, width='stretch')
        with right:
            chart = go.Figure(go.Scatter(x=drawdown.index, y=drawdown * 100, fill='tozeroy', name='낙폭'))
            chart.add_hline(y=-warning_limit, line_dash='dash', line_color='red')
            chart.update_layout(title='포트폴리오 낙폭 (%)',height=340,margin=dict(t=55,l=12,b=40,r=12))
            st.plotly_chart(chart, width='stretch')

        if len(returns)<60:
            st.caption('60거래일 미만이라 최근 변동성과 상관관계 계산은 보류합니다.')
            st.stop()
        st.subheader('종목별 성과 및 동반 하락')
        left, right = st.columns(2)
        with left:
            display = dict(zip(df['티커'], df['종목']))
            rows = []
            for ticker in tickers:
                price = prices[ticker]
                rows.append({
                    '종목': display[ticker], '티커': ticker, '비중(%)': float(weights[ticker]) * 100,
                    '20거래일(%)': (price.iloc[-1] / price.iloc[-21] - 1) * 100,
                    '60거래일(%)': (price.iloc[-1] / price.iloc[-61] - 1) * 100,
                    '60일 실현변동성(%)': returns[ticker].tail(60).std() * np.sqrt(252) * 100,
                })
            st.dataframe(pd.DataFrame(rows).round(2), hide_index=True, width='stretch')
        with right:
            corr = returns[tickers].tail(60).corr()
            chart = go.Figure(go.Heatmap(z=corr.values, x=corr.columns, y=corr.index,
                zmin=-1, zmax=1, zmid=0, colorscale='RdBu', reversescale=True,
                text=np.round(corr.values, 2), texttemplate='%{text}'))
            chart.update_layout(title='최근 60거래일 수익률 상관관계', height=350)
            st.plotly_chart(chart, width='stretch')

        st.subheader('과거 스트레스 구간')
        rolling5 = (1 + portfolio_returns).rolling(5).apply(np.prod, raw=True) - 1
        rolling20 = (1 + portfolio_returns).rolling(20).apply(np.prod, raw=True) - 1
        st.write(f'최악 1일: **{portfolio_returns.min():.2%}** · 최악 5거래일: **{rolling5.min():.2%}** · 최악 20거래일: **{rolling20.min():.2%}**')
        st.download_button('📥 위험 계산 CSV 저장',
            pd.DataFrame({'portfolio_return': portfolio_returns,
                'benchmark_return': returns[benchmark], 'drawdown': drawdown}).to_csv(index_label='Date').encode('utf-8-sig'),
            'miner_portfolio_risk.csv', 'text/csv')
except ValueError as exc:
    st.warning(str(exc))
except Exception as exc:
    st.error(f'분석 중 오류가 발생했습니다: {exc}')

st.divider()
note('주의: 고정 비중으로 매일 재조정한 가상 포트폴리오의 과거 분석입니다. 실제 계좌 실현 손익, 세금, 수수료, 환율, 시장충격은 반영하지 않습니다.', short='가상 손익 · 비용 제외')
