"""Smoke-test desktop and phone layouts against the runner's local Streamlit server."""
from playwright.sync_api import sync_playwright
from shutil import which
import subprocess
import sys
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
        for width in (390,360,320,1440):
            page=browser.new_page(viewport={'width':width,'height':850})
            page.goto(url)
            page.locator('.desk-title').wait_for()
            page.get_by_text('신호별 상세 분석',exact=True).first.wait_for()
            assert not page.locator('[data-testid="stException"]').count()
            title=page.locator('.desk-title').bounding_box()
            menu=page.locator('.st-key-desk_menu').is_visible()
            status=page.locator('.st-key-desk_health').bounding_box()
            print('header',width,title,status,menu,flush=True)
            assert status['x']+status['width']<=width
            assert title['height']<44
            assert menu==(width<769)
            assert abs(status['y']-title['y'])<30
            cards=page.locator('.desk-index')
            if cards.count()==2 and page.locator('.desk-spark').count()==2:
                a,b=[el.bounding_box() for el in cards.all()]
                print('cards',width,a,b,flush=True)
                curves=page.locator('.mini-plot i:nth-child(2)').evaluate_all('(els)=>els.map(el=>getComputedStyle(el).clipPath)')
                assert len(curves)==2 and all(v.startswith('polygon') for v in curves)
                assert a["y"]==b["y"]
                assert b['x']+b['width']<=width
                assert a['y']<350
            dock=page.locator('.st-key-desk_dock')
            assert dock.is_visible()==(width<769)
            if width<769:
                assert dock.get_by_role('link').count()==5
                for link in dock.get_by_role('link').all():
                    box=link.bounding_box()
                    assert box['height']>=42 and box['x']+box['width']<=width+1,box
            if width in (320,390,1440):
                from pathlib import Path
                Path('captures').mkdir(exist_ok=True)
                page.screenshot(path=f'captures/home{width}.png')
            if width==360:
                page.mouse.move(140,500)
                page.mouse.wheel(0,580)
                page.wait_for_timeout(350)
                print('navigation after scrolling',dock.bounding_box(),flush=True)
                page.mouse.wheel(0,-650)
            if width==390 and page.locator('.desk-index').count()==2 and page.locator('.desk-spark').count()==2:
                page.locator('.st-key-quick_view_0 button').click()
                page.get_by_text('업종별 증감',exact=True).first.wait_for()
                page.locator('.st-key-quick_view_1 button').click()
                page.get_by_text('주도주 교체 · 상세 분석',exact=True).first.wait_for()
                page.locator('.st-key-desk_menu button').click()
                # The collapsed sidebar stays in the DOM outside the phone viewport.
                page.locator('a:not([data-testid="stSidebarNavLink"])').filter(has_text='종목 발굴').first.click()
                page.locator('.desk-title').filter(has_text='종목 발굴').wait_for()
                page.locator('.st-key-scan_query, [data-testid="stAlert"]').first.wait_for()
                if page.locator('.st-key-scan_jump').count():
                    page.locator('.st-key-scan_jump button').click()
                    page.locator('.desk-title').filter(has_text='종목분석').wait_for()
                    page.locator('.st-key-miner_study_stock').wait_for()
            if width in (320,1440):
                page.get_by_role('button',name='관심 업종 순환매',exact=False).last.click()
                page.get_by_text('업종별 증감',exact=True).first.wait_for()
                page.get_by_text('구성 종목 거래대금 CSV',exact=True).first.wait_for()
                assert not page.locator('[data-testid="stException"]').count()
                assert page.locator('.st-key-sector_mode').last.bounding_box()['width']<=width
                page.get_by_text('KRX 업종지수',exact=True).last.click()
                page.get_by_text('지수별 비교',exact=True).first.wait_for()
                page.get_by_role('button',name='시장 신호 종합으로 돌아가기',exact=False).last.click()
                page.get_by_text('신호별 상세 분석',exact=True).first.wait_for()
                print('PASS sector layout',width,flush=True)
            if width in (360,1440):
                page.get_by_role('button',name='코스닥 주도주 교체',exact=False).last.click()
                page.get_by_text('주도주 교체 · 상세 분석',exact=True).first.wait_for()
                page.locator('.st-key-rotation_market, [data-testid="stAlert"]').first.wait_for()
                if page.locator('.st-key-rotation_market').count():
                    page.get_by_text('최근 20거래일',exact=True).first.wait_for()
                    assert page.get_by_role('radio',name='코스닥',exact=True).last.is_checked()
                    assert page.locator('.st-key-rotation_filter').bounding_box()['width']<=width
                    print('PASS rotation layout',width,flush=True)
                assert not page.locator('[data-testid="stException"]').count()
            if width==360:
                dock.get_by_role('link',name='순위',exact=True).click()
                search=page.locator('.st-key-miner_top200_search input')
                search.fill('005930')
                search.press('Enter')
                detail=page.locator('.st-key-rank_open button')
                detail.wait_for()
                page.screenshot(path='captures/rank360.png')
                detail.click()
                page.locator('.desk-title').filter(has_text='종목분석').wait_for()
                page.locator('.st-key-miner_study_stock').filter(has_text='005930').wait_for()
                dock.get_by_role('link',name='순위',exact=True).click()
                detail.wait_for()
                assert search.input_value()=='005930'
                page.locator('.st-key-top_reset button').click()
                detail.wait_for(state='detached')
                assert not search.input_value()
                print('PASS ranking, stock analysis and return',flush=True)
            if width in (320,1440):
                if width==320:
                    dock.get_by_role('link',name='방어',exact=True).click()
                else:
                    page.get_by_role('link',name='계좌 방어',exact=True).first.click()
                page.get_by_text('추천 현금 비중',exact=True).first.wait_for()
                page.get_by_text('시가·장중·종가 전체 CSV',exact=True).first.wait_for()
                page.screenshot(path=f'captures/guard{width}.png')
                page.get_by_text('변동성 백테스트 · 계좌 방어와 반등 비교',exact=True).last.click()
                page.get_by_text('반등 참여율',exact=True).first.wait_for()
                assert page.locator('.st-key-vol_focus').last.bounding_box()['width']<=width
                block=page.locator('.st-key-guard_cash_box').last.bounding_box()
                assert block['x']>=0 and block['x']+block['width']<=width+1
                assert not page.locator('[data-testid="stException"]').count()
                print('PASS defense layout',width,flush=True)
                if width==1440:
                    page.get_by_role('link',name='전략 연구실',exact=True).first.click()
                    page.get_by_text('변동성·현금 비중',exact=True).last.click()
                    page.get_by_text('계좌 방어에서 내 비중으로 비교하기',exact=True).first.wait_for()
                    page.get_by_text('반등 참여율',exact=True).first.wait_for()
                    assert not page.locator('[data-testid="stException"]').count()
                    print('PASS defense research route',flush=True)
            page.close()
        # Real upload and navigation in a fresh local browser session.
        import json
        from pathlib import Path
        from test_krx_inbox import stock
        rank=json.loads(Path('data/kr_flow.json').read_text())
        page=browser.new_page(viewport={'width':1440,'height':900})
        page.goto(url)
        page.get_by_text('신호별 상세 분석',exact=True).first.wait_for()
        page.get_by_role('link',name='자금 흐름',exact=True).click()
        page.get_by_text('KRX 원본 한 번에 연결',exact=False).first.click()
        page.locator('input[type="file"][multiple]').first.set_input_files([
            {'name':name+'.csv','mimeType':'text/csv','buffer':stock(rank,value)}
            for name,value in [('foreign',12),('institution',-7)]])
        page.get_by_text('KRX 원본이며 시장',exact=False).first.click()
        page.get_by_role('button',name='검증 후 모든 화면에 적용').click()
        page.get_by_text('연결됨 · 종목 200/200',exact=False).first.wait_for()
        page.get_by_role('link',name='TOP 200',exact=True).click()
        page.get_by_text('수급 확인 200/200',exact=False).first.wait_for()
        assert not page.locator('[data-testid="stException"]').count()
        print('PASS KRX batch upload from browser',flush=True)
        page.close()
        browser.close()
finally:
    server.terminate()
    server.wait(timeout=10)
