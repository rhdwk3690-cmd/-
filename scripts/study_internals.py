"""Compute historical market internals from KRX cached daily bars; no raw quotes exported."""
import json
from pathlib import Path
import sys

DATA = Path(__file__).resolve().parents[1] / 'data'


def trailing(bars, code, end, length):
    if end < length or code not in bars[end-length]:
        return None
    base = prev = bars[end-length][code][2]
    for row in bars[end-length+1:end+1]:
        v = row.get(code)
        if v is None or v[2] - v[3] != prev:
            return None
        prev = v[2]
    return prev / base - 1


def features(bars, prices, i):
    current = bars[i]
    assert len(current) >= 350
    amounts = sorted((v[5] for v in current.values()), reverse=True)
    up = sum(v[3] > 0 for v in current.values())
    down = sum(v[3] < 0 for v in current.values())
    share = 100 * sum(amounts[:10]) / sum(amounts)
    leaders = []
    if i >= 25:
        # Select using only the data available five sessions ago.
        old = bars[i-5]
        liquid = sorted(old, key=lambda c: (-old[c][5], c))[:100]
        ranked = [(r, c) for c in liquid if (r := trailing(bars, c, i-5, 20)) is not None]
        assert len(ranked) >= 20
        leaders = [x for _, c in sorted(ranked, reverse=True)[:20]
                   if (x := trailing(bars, c, i, 5)) is not None]
    beating = sum(x > prices[i]/prices[i-5]-1 for x in leaders)
    return [up, down, len(current)-up-down, round(share, 5), beating, len(leaders)]


def main(market):
    assert market in ('KOSPI', 'KOSDAQ')
    idx = json.loads((DATA/'krx_indices.json').read_text())
    pulse = json.loads((DATA/'pulse_breadth.json').read_text())
    days = sorted(idx)[-220:]
    assert len(days) == 220
    prices = [idx[d][market][0] for d in days]
    bars = [json.loads((Path('bt-cache')/market/(d+'.json')).read_text()) for d in days]
    matches = total = 0
    for i, day in enumerate(days):
        row = features(bars, prices, i)
        if day in pulse:
            ref = pulse[day][market]
            matches += row[:3] == ref[:3] and abs(row[3] - 100*ref[3]/ref[4]) < .00001
            total += 1
        print('INTERNAL', market, day, *row)
    print('CHECK', market, matches, total, 'matched dashboard sessions')
    assert total >= 20 and matches == total


if __name__ == '__main__':
    main(sys.argv[1])
