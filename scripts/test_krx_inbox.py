from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from test_krx_market import sample, DAY
from krx_inbox import ROLES, SLUGS, compile_files, suggest, read_private_delivery

def reject(fn,*args):
    try:fn(*args)
    except ValueError:return
    raise AssertionError(f'unexpected acceptance in {fn.__name__}')

def stock(rank,net):
    return ('일자,종목코드,거래대금_매도,거래대금_매수,거래대금_순매수\n'+''.join(
        f"{rank['date']},{row['ticker']},1000,{1000+net},{net}\n" for row in rank['top200'])).encode()

def test():
    rank=json.loads((ROOT/'data/kr_flow.json').read_text())
    rank['date']=DAY
    raw=[sample(i) for i in (1,2,3)]+[stock(rank,i) for i in (10,-7,-3)]
    inputs=dict(zip(ROLES,raw))
    out=compile_files(rank,inputs,'백만원')
    assert out['krx_import']['complete_codes']==200
    assert out['krx_import']['summary']['metrics']['ALL']['joint_net_krw']==600
    assert out['krx_markets']['markets']['코스피200 선물']['외국인']=={'net':3000000,'contracts':3}
    assert suggest('코스피200_20261211.csv',DAY)==ROLES[2]
    assert suggest('data_20261212140642.csv',DAY) is None
    assert suggest('코스피_개인.csv',DAY) is None
    reject(suggest,'외국인합계.csv',DAY)
    reject(suggest,'코스피_20261210.csv',DAY)
    reject(compile_files,rank,dict(inputs,기관합계=raw[3]),'원')
    reject(compile_files,rank,dict(inputs,외국인=raw[3].replace(b'2026-',b'2025-')),'원')
    reject(compile_files,rank,dict(inputs,코스피=raw[0].replace(b',201,',b',222,')),'원')
    reject(compile_files,rank,{'기관합계':raw[4]},'원')
    reject(compile_files,rank,inputs,'')
    reject(compile_files,dict(rank,status='stale'),inputs,'원')
    reject(compile_files,rank,{'코스피':sample().decode('cp949').replace('거래대금','거래대금(백만원)').encode()},'원')
    with TemporaryDirectory() as d:
        folder=Path(d)/DAY
        folder.mkdir()
        for name,content in zip(SLUGS,raw):
            (folder/(name+'.csv')).write_bytes(content)
        assert not read_private_delivery(d,rank,'백만원')
        (folder/'READY').touch()
        received=read_private_delivery(d,rank,'백만원')
        assert received['krx_markets']==out['krx_markets']
        assert received['krx_import']['rows']==out['krx_import']['rows']
        (folder/'foreign.csv').unlink()
        reject(read_private_delivery,d,rank,'백만원')
    print('PASS KRX six-file delivery, validation and date guards')

if __name__=='__main__':test()
