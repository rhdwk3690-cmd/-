"""Scheduled FreeSIS check. On timeout or unusable JSON body, read the two public daily tables."""
import json
import re
from datetime import datetime
from shutil import which
from urllib.error import URLError
from urllib.parse import urlsplit

import collect_kofia_liquidity as k
from import_kofia_tables import from_tables, load_rows

PAGE = 'https://freesis.kofia.or.kr/stat/FreeSIS.do?parentDivId=MSIS10000000000000&serviceId='


def parse_table(cells, width):
    series = {}
    for row in cells:
        values = [re.sub(r'^\s*\d+Row\s*\d+Column\s*', '', s).strip() for s in row]
        if not values or not re.fullmatch(r'\d{4}/\d\d/\d\d', values[0]):
            continue
        day = values[0].replace('/', '')
        if day in series or len(values) < width or not all(
                re.fullmatch(r'\d{1,3}(?:,\d{3})+|\d+', v) for v in values[1:width]):
            raise k.ValidationError('ambiguous or invalid daily table')
        series[day] = values[1:width]
    if len(series) < 5:
        raise k.ValidationError('insufficient overlap in FreeSIS visible rows')
    return series


def read_table(page, service):
    from playwright.sync_api import expect
    print('FreeSIS official daily table', service, flush=True)
    response = page.goto(PAGE + k.SERVICES[service][:-2], wait_until='domcontentloaded', timeout=25000)
    if not response or response.status != 200 or urlsplit(page.url).netloc != 'freesis.kofia.or.kr':
        raise k.ValidationError('unexpected table response')
    header = '투자자예탁금' if service == 'deposit' else '신용거래융자'
    for frame in page.frames:
        if urlsplit(frame.url).netloc != 'freesis.kofia.or.kr':
            continue
        try:
            expect(frame.get_by_role('gridcell').nth(4)).to_be_visible(timeout=12000)
        except AssertionError:
            continue
        content = re.sub(r'\s+', '', frame.locator('body').inner_text())
        if header not in content or '백만원' not in content:
            continue
        cells = [row.get_by_role('gridcell').all_inner_texts() for row in frame.get_by_role('row').all()[:70]]
        return parse_table(cells, 2 if service == 'deposit' else 4)
    raise k.ValidationError('official grid, expected header or KRW million unit missing')


def combine(previous, today, deposits, credits):
    start = previous['history'][-5]['date'].replace('-', '')
    days = {d for d in deposits if d >= start}
    if not days or days != {d for d in credits if d >= start}:
        raise k.ValidationError('unpaired FreeSIS dates')
    rows = load_rows([' '.join([d]+deposits[d]+credits[d]) for d in sorted(days)], today)
    report = from_tables(previous, today, rows)
    report['data_access_method'] = 'Official FreeSIS daily tables 060/070, automatic visible table cross-check'
    return report


def recover():
    from playwright.sync_api import sync_playwright
    previous = json.loads(k.DEST.read_text(encoding='utf-8'))
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=which('google-chrome'))
        try:
            page = browser.new_page(viewport={'width':1600,'height':1500},timezone_id='Asia/Seoul',locale='ko-KR')
            deposits = read_table(page,'deposit')
            credits = read_table(page,'credit')
        finally:
            browser.close()
    result = combine(previous, datetime.now(k.KST).date(), deposits, credits)
    if result['history'] != previous['history']:
        tmp = k.DEST.with_suffix('.tables.tmp')
        tmp.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        tmp.replace(k.DEST)
    print('FreeSIS daily tables verified', result['latest_date'])


if __package__:
    from . import kr_sessions as sessions_kr
else:
    import kr_sessions as sessions_kr

def scheduled():
    today = datetime.now(k.KST).date()
    if not sessions_kr.trading(today) and k.DEST.is_file():
        saved = json.loads(k.DEST.read_text(encoding='utf-8'))
        rows = saved.get('history') or []
        expected = sessions_kr.session(today).isoformat()
        if (saved.get('status') == 'official_source_validated' and saved.get('source') == k.SOURCE
                and saved.get('unit') == 'KRW_million' and len(rows) >= 60
                and [r['date'] for r in rows] == sorted({r['date'] for r in rows})
                and abs(rows[-1]['credit_million_krw'] - rows[-1]['credit_kospi_million_krw']
                        - rows[-1]['credit_kosdaq_million_krw']) <= 1
                and saved.get('latest_date') == rows[-1].get('date') == expected
                and all(type(rows[-1].get(col)) is int and rows[-1][col] > 0 for col in k.ANCHOR)):
            print('FreeSIS closed day, verified balances already cover', expected)
            return
    main()


def main():
    try:
        k.run()
    except k.ValidationError as error:
        if 'non-JSON body despite JSON header' not in str(error):
            raise
        print('FreeSIS JSON unavailable. Checking official tables once.', flush=True)
        recover()
    except (TimeoutError, URLError) as error:
        if not isinstance(getattr(error, 'reason', error), TimeoutError):
            raise
        print('FreeSIS JSON timed out. Checking official daily tables once.', flush=True)
        recover()


if __name__ == '__main__':
    scheduled()
