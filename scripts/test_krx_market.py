from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from krx_market_csv import parse, bundle, MARKETS
DAY='2026-12-11'
def sample(change=1):
    header='일자,투자자구분,거래량_매도,거래량_매수,거래량_순매수,거래대금_매도,거래대금_매수,거래대금_순매수'
    return (header+'\n'+'\n'.join(f'{DAY},{a},100,{100+q},{q},200,{200+q},{q}' for a,q in
            [('외국인',change),('기관합계',-change),('개인',0)])).encode('cp949')
def test():
    raw=sample()
    result=bundle(DAY,{MARKETS[i]:sample(i+1) for i in range(3)},'백만원')
    assert result['markets'][MARKETS[2]]['외국인']=={'net':3000000,'contracts':3}
    assert result['markets'][MARKETS[1]]['기관합계']=={'net':-2000000}
    assert result['markets'][MARKETS[0]]['개인']=={'net':0}
    for bad in [raw.replace(b'2026-',b'2025-'),raw.replace(b',201,',b',211,'),raw+b'\n'+raw.splitlines()[1],raw.splitlines()[0],b'']:
        try:parse(bad,DAY,MARKETS[0],'원')
        except ValueError:continue
        raise AssertionError('bad file accepted')
    try:bundle(DAY,{market:raw for market in MARKETS},'원')
    except ValueError:pass
    else:raise AssertionError('duplicate markets')
    print('PASS market CSV checks')
if __name__=='__main__':test()
