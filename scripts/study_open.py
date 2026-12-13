"""Separate sessions opening down 3% from daily losses reaching 3% later."""
import json
import sys
from pulse import ROOT, get


def main(market):
    assert market in ('KOSPI','KOSDAQ')
    names = {'KOSPI': ('코스피','코스피지수','KOSPI'), 'KOSDAQ': ('코스닥','코스닥지수','KOSDAQ')}
    idx = json.loads((ROOT/'krx_indices.json').read_text())
    days = sorted(idx)[-220:]
    for i in range(26,len(days)):
        day = days[i]
        if '--latest' in sys.argv and i < len(days)-1:
            continue
        prev = idx[days[i-1]][market][0]
        close, low, volume = idx[day][market]
        if close > .97*prev:
            continue
        rows = get('idx/'+market.lower()+'_dd_trd',day)
        if not rows:
            print("::warning::Opening data unavailable", market, day)
            continue
        hits = [r for r in rows if r['IDX_NM'].strip() in names[market]]
        if len(hits)!=1:
            raise ValueError(f'Index mismatch {market} {day}')
        r = hits[0]
        if (close,low,volume) != (float(r['CLSPRC_IDX']),float(r['LWPRC_IDX']),int(r['ACC_TRDVOL'])):
            raise ValueError(f'Historical data changed {market} {day}')
        opening = float(r['OPNPRC_IDX'])
        assert 0 < low <= opening <= float(r['HGPRC_IDX'])
        print('GAP',market,day,round(100*(opening/prev-1),6),int(opening<=prev*.97),flush=True)


if __name__ == '__main__':
    main(sys.argv[1])
