"""App smoke tests with local KRX records and deterministic external-price fixtures."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import numpy as np
import pandas as pd
import yfinance as yf
from streamlit.testing.v1 import AppTest

def prices(*args,**kw):
    # The only loss is the first day, to catch a missing MDD origin.
    from dashboard_quality import saved
    days=pd.bdate_range(end=saved('kr_flow')['date'],periods=260)
    values=np.linspace(80,95,260)
    values[0]=100
    values[1]=80
    return pd.DataFrame(dict(Close=values,High=values+1,Low=values-1,Open=values,Volume=10000),index=days)

def test(name,app):
    app.run()
    errors=[e.value for e in app.error if not (str(name).startswith('2_계좌') and '과거 최대 낙폭이 설정한' in e.value)]
    assert not app.exception and not errors,(name,app.exception,errors)
    print('PASS',name,len(app.metric),flush=True)
    return app

if __name__=='__main__':
    yf.download=prices
    app=test('home',AppTest.from_file(str(Path.cwd()/'app.py'),default_timeout=60))
    assert any('급락 위험 점검' in s.value for s in app.subheader)
    assert not any('새 자료 자동 반영' in s.value or '신용/예탁' in s.value for s in app.caption)
    assert any('하락 전환 점검' in s.value for s in app.subheader)
    def has_note(prefix):
        return any(c.value.startswith(prefix) for c in app.caption)
    assert not has_note('가격과 거래량 기반의 참고 지표')
    assert any('5거래일 전 대비' in c.value and 'KRX' in c.value for c in app.caption)
    app.toggle(key='dashboard_notes_menu').set_value(True)
    test('show notes from mobile menu', app)
    assert app.toggle(key='dashboard_notes_sidebar').value
    assert has_note('가격과 거래량 기반의 참고 지표')
    app.toggle(key='dashboard_notes_sidebar').set_value(False)
    test('hide notes from sidebar', app)
    assert not app.toggle(key='dashboard_notes_menu').value
    assert not has_note('가격과 거래량 기반의 참고 지표')
    assert any('하락 전환 점검 CSV' in s.proto.label for s in app.get('download_button'))
    if any(b.key=='turn_KOSPI' for b in app.button):
        app.button(key='turn_KOSPI').click()
        test('downturn to leaders',app)
        assert app.radio(key='rotation_market').value=='KOSPI'
        assert app.radio(key='rotation_filter').value=='전체'
        app.button(key='miner_signal_back').click()
        test('return to market conditions',app)
    assert any('위험 조건 CSV' in s.proto.label for s in app.get('download_button'))
    print('HOME', [w.value for w in app.warning],flush=True)
    app.button(key='miner_card_sector_BASKET').click()
    test('sector baskets',app)
    assert not app.warning,[w.value for w in app.warning]
    assert len(app.dataframe[0].value)>0 and len(app.dataframe[1].value)>0
    assert any(x.proto.label=='구성 종목 거래대금 CSV' for x in app.get('download_button'))
    app.radio(key='sector_days').set_value(10)
    app.radio(key='sector_axis').set_value('일평균 증감(억원)')
    app.radio(key='sector_trend').set_value('일별 거래대금(억원)')
    test('sector turnover',app)
    assert app.radio(key='sector_days').value==10
    for mode in ['KRX','KOSPI','KOSDAQ']:
        app.radio(key='sector_mode').set_value(mode)
        test('sector '+mode,app)
        assert not app.warning and len(app.dataframe[0].value)==(17 if mode=='KRX' else 21)
    app.button(key='miner_signal_back').click()
    test('sector return',app)
    app.button(key='miner_card_rotation_KOSPI').click()
    test('KOSPI rotation',app)
    if any(x.key=='rotation_market' for x in app.radio):
        assert app.radio(key='rotation_market').value=='KOSPI'
        assert any('20거래일 추이 CSV' in x.proto.label for x in app.get('download_button'))
        app.radio(key='rotation_market').set_value('KOSDAQ')
        app.radio(key='rotation_filter').set_value('전체')
        test('KOSDAQ rotation',app)
        assert 20<=len(app.dataframe[0].value)<=40
        code=app.dataframe[0].value.iloc[0]['종목코드']
        app.text_input(key='rotation_query').set_value(code)
        test('rotation search',app)
        assert len(app.dataframe[0].value)==1
        app.radio(key='rotation_mode').set_value('거래대금 비중 변화')
        test('rotation turnover',app)
        app.radio(key='rotation_mode').set_value('날짜별 표')
        test('rotation dated history',app)
        assert len(app.dataframe[-1].value)==20
        print('PASS rotation market, drill-down, search and exports')
    app.button(key='miner_signal_back').click()
    test('rotation return',app)
    app.button(key='miner_signal_refresh').click()
    test('refresh indices',app)
    app.button(key='desk_health').click()
    test('source dates',app)
    assert any('범위와 출처' in d.value.columns for d in app.dataframe)
    for detail in ['시장 체력','매도 압력','반등 확인','추세 차트','증시 자금','외국인·기관 수급']:
        app.session_state['miner_signal_view']=detail
        test(detail,app)
    for page in sorted(Path('pages').glob('[12]_*.py')):
        a=test(page.name,AppTest.from_file(str(page.resolve()),default_timeout=40))
        if page.name.startswith('1_'):
            def tiles():
                return {b.key for b in a.button if (b.key or '').startswith('overview_tile_')}
            assert tiles()=={f'overview_tile_{i}' for i in (0,1,2,5,8,9)}
            a.selectbox(key='overview_region').select('전체 12개')
            test('all markets',a)
            assert len(tiles())==12
            a.selectbox(key='overview_region').select('핵심 6개')
            assert any('야간 체결 CSV' in x.proto.label for x in a.get('file_uploader'))
            from scripts.night_quote import parse,KST
            from datetime import datetime
            raw='출처,시장구분,상품명,결제월,체결시각,체결가,기준가격\nKRX,야간,코스피200선물,202703,2026-12-11 22:10:00,500.25,500.00'
            a.session_state['night_manual']=parse(raw.encode(),datetime.now(KST))
            test('night quote',a)
            assert any(x.value=='500.25p' for x in a.metric)
        if page.name.startswith('2_계좌'):
            def metric(label):
                return next(m.value for m in a.metric if m.label==label)
            assert metric('시나리오 기준 추천')=='56.6%',list(a.metric)
            assert any('시가·장중·종가' in x.proto.label for x in a.get('download_button'))
            assert any(x.proto.label=='전략 비교 CSV' for x in a.get('download_button')),[w.value for w in a.warning]
            a.radio(key='vol_focus').set_value('20일 변동성')
            a.selectbox(key='vol_fee').select(.30)
            a.radio(key='vol_chart').set_value('고점 대비 낙폭')
            test('defense volatility comparison',a)
            assert metric('시나리오 기준 추천')=='56.6%'
            assert any('반등 참여율(%)' in d.value.columns for d in a.dataframe)
            assert not a.checkbox
            if any(x.key=='guard_use_gap' for x in a.toggle):
                a.toggle(key='guard_use_gap').set_value(True)
                test('defense gap history',a)
                assert float(metric('시나리오 기준 추천')[:-1])>=56.6
            a.number_input(key='guard_loan').set_value(500.)
            test('defense borrowing',a)
            assert float(metric('시나리오 기준 추천')[:-1])>=71
            a.number_input(key='guard_peak').set_value(1160.)
            test('defense headroom',a)
            assert metric('경고선까지 허용 손실')=='14.00만원'
            # Simulate editing one weight before editing its counterpart.
            def edit_weights(changes):
                a.session_state['guard_positions']={'edited_rows':changes,'added_rows':[],'deleted_rows':[]}
                a.run()
                assert not a.exception,a.exception
            edit_weights({0:{'비중(%)':15.}})
            assert any('비중 합계' in e.value for e in a.error),a.error
            edit_weights({0:{'비중(%)':15.},1:{'비중(%)':35.}})
            assert metric('경고선까지 허용 손실')=='14.00만원'
            assert a.number_input(key='guard_loan').value==500
            print('PASS defense weight editing',flush=True)
            edit_weights({0:{'종목':'현금','비중(%)':100.},1:{'비중(%)':0.},2:{'비중(%)':0.},3:{'비중(%)':0.}})
            assert any('현금 100%' in i.value for i in a.info),[e.value for e in a.error]
            a.button(key='reset_example').click()
            test('defense reset',a)
            assert metric('시나리오 기준 추천')=='56.6%'
            a.radio(key='guard_source').set_value('외부 장기 시세')
            test('defense consent',a)
            assert not any('MDD' in m.label for m in a.metric)
            a.checkbox(key='guard_external').set_value(True)
            test('defense extended history',a)
            mdd=next(m.value for m in a.metric if 'MDD' in m.label)
            assert mdd=='-20.0%',mdd
    for module,func in [('flow_pages','cashflow'),('pulse_ui','show_etf'),('flow_pages','top200'),('stock_analysis_ui','render'),('strategy_research_ui','render')]:
        a=test(module+'.'+func,AppTest.from_string(f'from {module} import {func}\n{func}()',default_timeout=45))
        if func=='top200':
            assert any('외국인·기관 수급 미확인' in m.value for m in a.markdown)
            assert not any('동반 매' in m.label for m in a.metric)
            a.selectbox(key='earnings_screen').select('매출·영업이익 동반 증가')
            test('earnings',a)
            assert 0<len(next(d.value for d in a.dataframe if '순위' in d.value.columns))<200
            for name in ['실적','수급','전체 열']:
                a.radio(key='top_columns').set_value(name)
                test('TOP200 '+name,a)
            assert any('수급강도(%)' in d.value.columns and '순위' in d.value.columns for d in a.dataframe)
        if module=='pulse_ui' and a.metric:
            # The default 50 rows are a moving rank, never the entire ETF universe.
            a.selectbox(key='etf_rows').select('전체')
            test('all ETF rows',a)
            whole=a.metric[1].value
            initial=set(a.dataframe[0].value['ETF'])
            assert {'KODEX 200','TIGER 미국S&P500'} <= initial
            a.checkbox(key='etf_exclude_kr').check()
            test('ETF domestic index filter',a)
            domestic=set(a.dataframe[0].value['ETF'])
            assert 'KODEX 200' not in domestic and 'TIGER 미국S&P500' in domestic
            a.checkbox(key='etf_exclude_kr').uncheck()
            a.checkbox(key='etf_exclude_us').check()
            test('ETF US index filter',a)
            us=set(a.dataframe[0].value['ETF'])
            assert 'TIGER 미국S&P500' not in us and 'KODEX 200' in us
            a.checkbox(key='etf_exclude_kr').check()
            test('ETF combined index filters',a)
            filtered=set(a.dataframe[0].value['ETF'])
            assert filtered == domestic & us
            assert {'TIGER 200 IT','KODEX 미국S&P500금융','TIGER 미국배당다우존스'} <= filtered
            assert a.metric[1].value!=whole
            a.checkbox(key='etf_exclude').check()
            a.text_input(key='etf_query').set_value('069500')
            test('ETF index filter no results',a)
            assert not a.dataframe and not a.metric and not a.get('download_button')
            a.text_input[0].set_value('반도체')
            test('ETF search',a)
            assert a.metric[1].value!=whole
            assert all('반도체' in x and '레버리지' not in x and '인버스' not in x for x in a.dataframe[0].value['ETF'])
            assert len(a.get('download_button'))==2
    screen=test('candidates',AppTest.from_string('from opportunity_ui import render\nrender()',default_timeout=45))
    if screen.metric:
        assert len(screen.metric)==4
        screen.selectbox(key='scan_view').select('전체 판정')
        test('all decisions',screen)
        assert len(screen.dataframe[-1].value)==200
        screen.text_input(key='scan_query').set_value(screen.dataframe[-1].value['종목코드'].iloc[0])
        test('find ticker',screen)
        assert len(screen.dataframe[-1].value)==1
        for k in ('scan_dual','scan_positive','scan_margin'):screen.checkbox(key=k).check()
        test('combined filters',screen)
        screen.button(key='scan_reset').click()
        test('reset filters',screen)
        assert screen.text_input(key='scan_query').value==''
        assert all(not screen.checkbox(key=k).value for k in ('scan_dual','scan_positive','scan_margin'))
        assert screen.selectbox(key='scan_view').value=='조건 충족'
    from dashboard_quality import combined,saved
    from market_regime import verified_adr20
    from datetime import date,timedelta
    adr=combined(saved('pulse_breadth'))
    day=date.fromisoformat(adr['latest_date'])
    assert verified_adr20(adr,as_of=day)[0]
    assert not verified_adr20(adr,as_of=day+timedelta(days=1))[0]
    print('PASS aligned ADR',day,adr['adr20']['value_pct'])
    bt=test('TOP200 portfolio',AppTest.from_string('from backtest_ui import render\nrender()',default_timeout=45))
    assert len(bt.metric)==4
    assert not any('반복 손절은 같은 종목' in c.value for c in bt.caption)
    assert any('모의투자' in c.value and '거래일' in c.value for c in bt.caption)
    bt.selectbox(key='bt_case').select('손절 후 5일 대기')
    bt.radio(key='bt_view').set_value('고점 대비 낙폭')
    bt.radio(key='bt_subset').set_value('반복 손절')
    test('stopout comparison',bt)
    bt.text_input(key='bt_search').set_value('no match')
    test('empty filtered trades',bt)
    assert bt.info
    from test_krx_market import sample
    from krx_market_csv import bundle, MARKETS
    from dashboard_quality import saved
    day=saved('kr_flow')['date']
    imported=AppTest.from_string('from flow_pages import cashflow\ncashflow()',default_timeout=45)
    imported.session_state['krx_markets']=bundle(day,{m:sample(i+1).replace(b'2026-12-11',day.encode()) for i,m in enumerate(MARKETS)},'백만원')
    test('KRX cash and futures import',imported)
    balances=[m for m in imported.metric if m.label in ('예탁금','신용융자')]
    assert len(balances)==2 and all(float(m.value.replace(',',''))>0 for m in balances)
    flows=[m for m in imported.metric if m.label.startswith('현물 합계')]
    assert len(flows)==3 and flows[0].value=='+0.03억'
    assert len(imported.dataframe[0].value)==30 and '출처' in imported.dataframe[0].value
    assert len(imported.dataframe[1].value)==9
    from scripts.test_portal import Mock
    from scripts.data_portal import read_day
    private=AppTest.from_string('from flow_pages import load_top\nfrom pulse_ui import read\nimport streamlit as st\nst.write(load_top()[1]["source"],len(read("etf")))',default_timeout=45)
    private.session_state['portal_snapshot']=read_day(Mock(),day)
    test('portal session',private)
    assert any('공공데이터포털' in x.value for x in private.markdown)
    private.session_state['portal_snapshot']={}
    test('default source',private)
    assert all('공공데이터포털' not in x.value for x in private.markdown)
    from scripts.report_period import eligible
    r=saved('kr_flow')
    d=saved('kr_dart_quarters')['rows']
    period, pairs=eligible(d,[x['ticker'] for x in r['top200']],day)
    assert all(v['period']==period and v['filing_date']<=day for v in pairs.values())
    print('PASS same-period filings',period,len(pairs))
