"""Smoke-test desktop and phone layouts against the runner's local Streamlit server."""
from playwright.sync_api import sync_playwright, expect
from shutil import which
import re
import subprocess
import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from urllib.request import urlopen
import time

url='http://127.0.0.1:8501'
server=subprocess.Popen([sys.executable,'-m','streamlit','run','app.py','--server.address=127.0.0.1',
                         '--server.port=8501','--server.headless=true','--browser.gatherUsageStats=false'])
try:
    for _ in range(40):
        try:
            with urlopen(url+'/_stcore/health',timeout=1) as r:
                if r.status==200:break
        except OSError:time.sleep(.3)
    with sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=which('google-chrome'))
        from index_cards_ui import combined
        from scripts.test_kis_quotes import paired_fixture
        panel=combined(*paired_fixture())
        styles=Path('terminal.css').read_text()
        for width in (390,360,320,1440):
            page=browser.new_page(viewport={'width':width,'height':850})
            page.set_content('<style>body{margin:0;padding:16px;font-family:sans-serif}*{box-sizing:border-box}'+styles+
                             '</style><main class="stApp">'+panel+'</main>')
            live=page.locator('.pair-live')
            expect(live).to_have_count(2)
            assert live.evaluate_all('(nodes)=>nodes.every(e=>e.scrollWidth<=e.clientWidth && e.getBoundingClientRect().right<=window.innerWidth)')
            assert (live.first.bounding_box()['y']==live.last.bounding_box()['y'])==(width>768)
            print('PASS combined intraday cards',width,flush=True)
            page.goto(url)
            page.locator('.desk-title').wait_for()
            page.get_by_role('tab',name='상세 분석',exact=True).first.wait_for()
            # Streamlit can mount the page links after the tab strip on a cold session.
            dock=page.locator('.st-key-desk_dock')
            expect(dock.locator('a')).to_have_count(5,timeout=15000)
            expect(dock.locator('.st-key-dock_current')).to_have_text(re.compile(r'시장\s*$'),timeout=15000)
            if width<769:
                expect(dock).to_be_visible()
            else:
                expect(dock).to_be_hidden()
            assert not page.locator('[data-testid="stException"]').count()
            title=page.locator('.desk-title').bounding_box()
            menu=page.locator('.st-key-desk_menu').is_visible()
            status=page.locator('.st-key-desk_health').bounding_box()
            print('header',width,title,status,menu,flush=True)
            assert status['x']+status['width']<=width
            assert title['height']<44
            assert menu==(width<769)
            assert abs(status['y']-title['y'])<30
            if width==1440:
                expect(page.locator('[data-testid="stSidebar"] a').filter(has_text='주도주 찾기')).to_be_visible()
            cards=page.locator('.desk-pair .desk-index')
            expect(cards).to_have_count(2)
            expect(page.locator('.mb-panel .mb-row')).to_have_count(3)
            assert page.locator('.desk-pair .desk-index, .mb-panel, .mb-panel b, .mb-funds strong').evaluate_all(
                '(nodes)=>nodes.every(e=>e.scrollWidth<=e.clientWidth+1 && e.getBoundingClientRect().right<=window.innerWidth+1)')
            expect(page.locator('.mb-pair')).to_have_count(0)
            expect(cards.locator('.desk-trend')).to_have_count(2)
            expect(cards.locator('.desk-foot')).to_have_count(2)
            assert (cards.first.bounding_box()['y']==cards.last.bounding_box()['y'])==(width>768)
            if width==390:
                page.locator('.st-key-desk_menu button').click()
                # The collapsed sidebar stays in the DOM outside the phone viewport.
                page.locator('[data-testid="stPopoverBody"] a').filter(has_text='종목 발굴').first.click()
                page.locator('.desk-title').filter(has_text='종목 발굴').wait_for()
                page.locator('.st-key-scan_reset, [data-testid="stAlert"]').first.wait_for(state='attached')
                if page.locator('.st-key-scan_reset').count():
                    page.get_by_text('실적·상대강도·추세 조건 설정',exact=True).first.click()
                    page.locator('.st-key-scan_reset').wait_for()
                if page.locator('.st-key-scan_jump').count():
                    page.locator('.st-key-scan_jump button').click()
                    page.locator('.desk-title').filter(has_text='종목 분석').wait_for()
                    page.locator('.st-key-miner_study_stock').wait_for()
            if width in (320,1440):
                page.get_by_role('tab',name='상세 분석',exact=True).first.click()
                page.get_by_role('button',name='관심 업종 순환매',exact=False).last.click()
                page.get_by_text('업종별 증감',exact=True).first.wait_for()
                page.get_by_text('구성 종목 거래대금 CSV',exact=True).first.wait_for()
                assert not page.locator('[data-testid="stException"]').count()
                assert page.locator('.st-key-sector_mode').last.bounding_box()['width']<=width
                page.get_by_text('KRX 업종지수',exact=True).last.click()
                page.get_by_text('지수별 비교',exact=True).first.wait_for()
                page.get_by_role('button',name='시장 신호 종합으로 돌아가기',exact=False).last.click()
                page.get_by_role('tab',name='상세 분석',exact=True).first.click()
                page.get_by_role('button',name='관심 업종 순환매',exact=False).last.wait_for()
                print('PASS sector layout',width,flush=True)
            if width in (360,1440):
                page.get_by_role('tab',name='상세 분석',exact=True).first.click()
                page.get_by_role('button',name='코스닥 주도주 찾기',exact=False).last.click()
                page.get_by_text('주도주 찾기 · 상세 분석',exact=True).first.wait_for()
                page.locator('.st-key-rotation_market, [data-testid="stAlert"]').first.wait_for()
                if page.locator('.st-key-rotation_market').count():
                    page.get_by_text('최근 20거래일',exact=True).first.wait_for()
                    assert page.get_by_role('radio',name='코스닥',exact=True).last.is_checked()
                    assert page.locator('.st-key-rotation_filter').bounding_box()['width']<=width
                    print('PASS rotation layout',width,flush=True)
                assert not page.locator('[data-testid="stException"]').count()
            if width in (320,1440):
                if width==320:
                    page.locator('.st-key-desk_menu button').click()
                    page.locator('[data-testid="stPopoverBody"] a').filter(has_text='계좌 방어').first.click()
                else:
                    page.locator('[data-testid="stSidebar"] a').filter(has_text='계좌 방어').first.click()
                page.get_by_text('추천 현금 비중',exact=True).first.wait_for()
                if width==320:
                    expect(page.get_by_role('dialog',name='메뉴',exact=True)).to_be_hidden()
                page.get_by_text('시가·장중·종가 전체 CSV',exact=True).first.wait_for()
                page.get_by_role('tab',name='백테스트',exact=True).last.click()
                page.get_by_text('반등 참여율',exact=True).first.wait_for()
                assert page.locator('.st-key-vol_focus').last.bounding_box()['width']<=width
                page.get_by_role('tab',name='손실·현금 비중',exact=True).last.click()
                block=page.locator('.st-key-guard_cash_box').last.bounding_box()
                assert block['x']>=0 and block['x']+block['width']<=width+1
                assert not page.locator('[data-testid="stException"]').count()
                print('PASS defense layout',width,flush=True)
                if width==1440:
                    page.locator('[data-testid="stSidebar"] a').filter(has_text='연구실').first.click()
                    page.get_by_text('변동성·현금 비중',exact=True).last.click()
                    page.get_by_text('계좌 방어에서 내 비중으로 비교하기',exact=True).first.wait_for()
                    page.get_by_text('반등 참여율',exact=True).first.wait_for()
                    assert not page.locator('[data-testid="stException"]').count()
                    print('PASS defense research route',flush=True)
                if width==320:
                    page.locator('.st-key-desk_menu button').click()
                    page.locator('[data-testid="stPopoverBody"] a').filter(has_text='ETF').first.click()
                else:
                    page.locator('[data-testid="stSidebar"] a').filter(has_text='ETF').first.click()
                page.get_by_text('전체 ETF',exact=True).first.wait_for()
                for key in ('etf_exclude','etf_exclude_kr','etf_exclude_us'):
                    box=page.locator('.st-key-'+key+' label').first
                    bounds=box.bounding_box()
                    assert bounds['x']>=0 and bounds['x']+bounds['width']<=width+1
                page.get_by_text('국내 지수 제외',exact=True).first.click()
                page.get_by_text(re.compile('검색 결과 [0-9,]+개')).first.wait_for()
                assert not page.locator('[data-testid="stException"]').count()
                print('PASS ETF index filter layout',width,flush=True)
            page.close()
        # Real upload and navigation in a fresh local browser session.
        import json
        from pathlib import Path
        from test_krx_inbox import stock
        rank=json.loads(Path('data/kr_flow.json').read_text())
        page=browser.new_page(viewport={'width':1440,'height':900})
        page.goto(url)
        page.get_by_role('tab',name='상세 분석',exact=True).first.wait_for()
        page.locator('[data-testid="stSidebar"] a').filter(has_text='자금 흐름').click()
        page.get_by_role('tab',name='자료 연결',exact=True).first.click()
        page.get_by_text('KRX 원본 한 번에 연결',exact=False).first.click()
        page.locator('input[type="file"][multiple]').first.set_input_files([
            {'name':name+'.csv','mimeType':'text/csv','buffer':stock(rank,value)}
            for name,value in [('foreign',12),('institution',-7)]])
        page.get_by_text('KRX 원본이며 시장',exact=False).first.click()
        page.get_by_role('button',name='검증 후 모든 화면에 적용').click()
        page.get_by_text('연결됨 · 종목 200/200',exact=False).first.wait_for()
        page.locator('[data-testid="stSidebar"] a').filter(has_text='TOP 200').first.click()
        page.get_by_text('수급 확인 200/200',exact=False).first.wait_for()
        assert not page.locator('[data-testid="stException"]').count()
        print('PASS KRX batch upload from browser',flush=True)
        ticker=rank['top200'][1]['ticker']
        field=page.locator('.st-key-miner_top200_search input')
        field.fill(ticker)
        field.press('Enter')
        page.get_by_text('1개',exact=True).first.wait_for()
        page.locator('.st-key-top_jump button').click()
        page.locator('.st-key-miner_study_stock').wait_for()
        expect(page.locator('.st-key-miner_study_stock input').first).to_have_value(re.compile(ticker))
        page.locator('[data-testid="stSidebar"] a').filter(has_text='TOP 200').first.click()
        expect(field).to_have_value(ticker)
        page.locator('.st-key-top_reset button').click()
        expect(field).to_have_value('')
        page.get_by_text('200개',exact=True).first.wait_for()
        print('PASS ticker navigation, filter retention and reset',flush=True)
        page.close()
        browser.close()
finally:
    server.terminate()
    server.wait(timeout=10)
