"""Fetch raw stock quotes for the latest 220 KRX sessions in an Actions cache only."""
import json, sys
from pathlib import Path
from pulse import get,ROOT

def series(m):
    folder=Path('bt-cache')/m
    folder.mkdir(parents=True,exist_ok=True)
    dates=sorted(json.loads((ROOT/'krx_indices.json').read_text()))[-220:]
    if len(dates)<100: raise ValueError('insufficient index observations')
    for day in dates:
        path=folder/(day+'.json')
        if path.exists(): continue
        endpoint={'KOSPI':'stk','KOSDAQ':'ksq'}[m]
        raw=get('sto/'+endpoint+'_bydd_trd',day)
        out={}
        for row in raw:
            code=(row.get('ISU_SRT_CD') or row['ISU_CD']).strip().removeprefix('A')
            if len(code)!=6 or not code.isalnum(): continue
            if code in out: raise ValueError('duplicate ticker')
            try:
                h,l,c,d,o,v=[int(str(row[k]).replace(',','')) for k in
                   ('TDD_HGPRC','TDD_LWPRC','TDD_CLSPRC','CMPPREVDD_PRC','TDD_OPNPRC','ACC_TRDVAL')]
            except (ValueError,TypeError):continue
            if h>=max(o,c)>=min(o,c)>=l>0 and v>0 and c-d>0:
                out[code]=[h,l,c,d,o,v]
        if len(out)<350: raise ValueError(f'{day} {m} incomplete')
        path.write_text(json.dumps(out,separators=(',',':')))
        print(day,m,len(out),flush=True)

if __name__=='__main__':series(sys.argv[1])
