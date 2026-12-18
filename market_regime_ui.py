"""Evidence-based market environment view; never suggests portfolio weights."""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st
from dashboard_notes import note
from market_regime import classify_environment, RULE_VERSION

ROOT=Path(__file__).resolve().parent
KST=ZoneInfo('Asia/Seoul')


def _json(path):
    try:
        if path=='data/kr_kofia_liquidity.json':
            from kofia_runtime import display as current
            return current()
        return json.loads((ROOT/path).read_text(encoding='utf-8'))
    except (OSError,ValueError,TypeError):
        return None


def _sources_info():
    """Additional independent evidence; NONE changes entry-environment result."""
    k=_json('data/kr_kofia_liquidity.json')
    from kofia_runtime import source_label
    if k and k.get('status') in ('official_source_validated','kis_crosschecked') and k.get('unit')=='KRW_million' and len(k.get('history',[]))>=20:
        h=k['history'];x=h[-1]
        if isinstance(x.get('deposit_million_krw'),int) and isinstance(x.get('credit_million_krw'),int) and x['deposit_million_krw']>0:
            dep=x['deposit_million_krw']/1e6;cred=x['credit_million_krw']/1e6
            age=(datetime.now(KST).date()-datetime.fromisoformat(x['date']).date()).days
            if age<0 or age>5:
                st.warning(f'증시 자금 자료 기준일 {x["date"]} · 지연으로 비교 보류')
            else:
                st.caption(f'{source_label(k)} **{x["date"]}** · 예탁금 {dep:.2f}조 · 신용 {cred:.2f}조 · 신용/예탁 {cred/dep*100:.1f}%')
    from krx_market_ui import current
    from dashboard_quality import saved
    day=saved('kr_flow').get('date')
    m=current(day)
    if '코스피' in m and '코스닥' in m:
        net=sum(m[key]['외국인']['net'] for key in ('코스피','코스닥'))
        st.caption(f'KRX 현물 외국인 순매수 **{day}** · 코스피+코스닥 {net/1e8:+,.2f}억원 · 기타외국인 제외')


def render_market_environment_compact(states, datasets, oneil_market_state, quality_reports=None, *, preview=False, adr=None, show_card=True):
    """Compact, clickable environment headline. Detail opens only on request.

    Reuses the independent audits calculated by the market signal home;
    no new market score, no changed rule, no data interpolation.
    """
    from market_signal_qa import assess_market_signal
    if quality_reports is None:
        quality_reports = {}
        for name in ('KOSPI', 'KOSDAQ'):
            if name in datasets:
                try:
                    quality_reports[name] = assess_market_signal(datasets[name], oneil_market_state)
                except Exception as exc:
                    quality_reports[name] = {'status':'withheld', 'reason':type(exc).__name__}
    from market_signal_adr_ui import read_adr
    result = classify_environment(
        states, quality_reports, adr if preview else read_adr()[0],
        today=datetime.now(KST).date(),preview=preview)
    bounds=None
    if preview and adr is None and result['code']=='withheld':
        from market_regime import breadth_sensitivity
        from dashboard_quality import saved
        dates=[[str(d)[:10] for d in datasets[m].index[-20:]] for m in ('KOSPI','KOSDAQ')]
        if dates[0]==dates[1]:
            bounds=breadth_sensitivity(result,quality_reports,dates[0],saved('pulse_breadth'))
        issues=(st.session_state.get('_preview_observations') or (None,None,None))
        if issues[0]==result.get('date') and issues[2]:
            counts,reasons=issues[2]
            missing=[m+' '+reasons.get(m,'종목 수 미확인') for m in ('KOSPI','KOSDAQ')
                     if counts.get(m,[None])[0] is None]
            if missing and result['reasons']==['검증된 ADR20 저장 파일이 없습니다']:
                result['reasons']=['ADR20 산출 대기 · '+' · '.join(missing)]
    label=('조건부 분석 · '+bounds['status']) if bounds and bounds['status'] else result['status']
    from html import escape
    metrics=''
    if result['code']=='withheld' and preview and adr is None:
        flags=result.get('price_flags')
        if flags is None:flags='—'
        metrics=f'<div><small>추세 조건</small><b>{flags} / 8</b></div><div><small>ADR20</small><b>확인 중</b></div>'
    if result['code']!='withheld':
        metrics=(f'<div><small>마감 ADR20</small><b>{result["adr20"]["value"]:.1f}%</b></div>'
                 f'<div><small>추세 조건</small><b>{result["price_flags"]} / 8</b></div>'
                 f'<div><small>유효 FTD</small><b>{result["ftd_count"]} / 2</b></div>')
    day=escape(str(result.get('date') or '기준일 확인 중'))
    if preview:day='한투 잠정 · '+day
    # 행동 게이트가 위에 있으면 같은 판정을 카드로 또 보여주지 않는다.
    # 판정 근거 펼침은 그대로 유지한다.
    if show_card:
        st.html(f'<section class="regime {result["code"]}">'
                f'<div><small>시장 환경　·　{day}</small><strong>{escape(label)}</strong></div>'
                f'<div class="regime-stats">{metrics}</div></section>')
        if bounds and bounds['status']:
            st.caption('ADR20 미수신 · 마지막 날 종목 수가 전일의 115% 이내라면 등락과 관계없이 같은 결과입니다.')
    with st.expander('시장 환경 판정 근거와 기준',expanded=result['code']=='withheld'):
        if result['code'] == 'withheld':
            if bounds:
                st.write(f"추세 {result['price_flags']}/8 · 유효 DD 코스피 {result['dd_counts']['KOSPI']}회, 코스닥 {result['dd_counts']['KOSDAQ']}회 · FTD {result['ftd_count']}개 지수")
                st.caption(f"직전 19거래일 상승 합계 {bounds['up']:,}개 · 하락 합계 {bounds['down']:,}개. 마지막 날 종목 수가 전일의 115% 이하({bounds['cap']:,}개)라는 가정입니다.")
                st.write(f"전부 하락 가정 {bounds['low']:.2f}% → {bounds['labels'][0]} / 전부 상승 가정 {bounds['high']:.2f}% → {bounds['labels'][1]}")
                st.caption('가정에 따른 ADR20 범위입니다. 실제 등락 수를 확인할 때까지 확정 판정과 기록은 보류합니다.')
            else:
                st.warning('독립 검증이 통과되지 않아 시장 환경 판정을 보류합니다.')
            for why in result.get('reasons', []):
                st.write('• ' + str(why))
            st.caption('검증되지 않은 거래량이나 다른 날짜의 ADR을 임의 보정하지 않습니다.')
        else:
            a, b, c = st.columns(3)
            a.metric('가격 추세', f'{result["price_flags"]}/8')
            b.metric('전체 시장 ADR20', f'{result["adr20"]["value"]:.2f}%')
            c.metric('유효 DD', f'코스피 {result["dd_counts"]["KOSPI"]} / 코스닥 {result["dd_counts"]["KOSDAQ"]}')
            st.caption(f'지수 종가 {result["date"]} · ADR {result["adr20"]["date"]} · 독립 검증 FTD {result["ftd_count"]}개 지수')
            st.markdown('**판정 근거**')
            for why in result.get('reasons', []):
                st.write('• ' + str(why))
            if result['code'] == 'defensive':
                st.warning('포지션 확대보다 위험 노출과 보유 종목의 추세 이탈을 우선 점검할 환경입니다. 전량 매도 신호는 아닙니다.')
            elif result['code'] in ('conditional', 'expansion'):
                st.info('시장의 진입 환경만 관찰한 결과입니다. 실제 매수에는 분기 이익 증가·상대강도·DI/ADX·ATR 등 종목별 검증이 필요합니다.')
        if st.toggle('판정 기준·출처 더 보기', value=False, key='miner_compact_env_rules'):
            st.markdown("""- **방어 우선:** 한 지수의 유효 DD가 4회 이상, 또는 추세≤3/8 & ADR20<80%, 또는 추세≤2/8 & ADR20<100%.
- **매수 확대 조건 검토:** 양 지수 검증된 FTD, 추세≥6/8, 지수별 DD≤2회, ADR20≥110%, 양 지수 시장 상태 상승 확인.
- **조건부 시험 진입:** 최소 한 지수의 유효 FTD, 추세≥4/8, DD≤2회, ADR20≥90%.
- **반등 관찰:** 위 세 환경에 들지 않는 검증 완료 구간.
- **판정 보류:** 데이터 누락, 독립검증 실패, 기준일 불일치 또는 지연.

기준값은 백테스트로 입증된 것이 아닌 **초기 가설**이며, 이 분류는 개별 종목 매수·매도 신호가 아닙니다.""")
            _sources_info()
            st.caption(f'판정 버전: {RULE_VERSION} · DD·FTD는 독립검증을 통과한 경우만 사용')
        stamp = result.get('date') or '확인 대기'
        note(f'가격 기준일 {stamp} · 검증된 원자료만 사용 · 연구용 시장 환경 관찰, 매매 지시 아님', short=f'가격 기준일 {stamp}')


def render_market_environment(states, datasets, oneil_market_state):
    """Keep research history below the market evidence panel, initially folded.

    The compact primary status now appears at the very top of market signal home.
    """
    from market_regime_journal_ui import render_journal_history
    with st.expander('📚 시장 환경 판정 이력 · 5·20·60거래일 사후성과', expanded=False):
        render_journal_history()
