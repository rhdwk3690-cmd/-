"""Refresh the last 45 sessions, keeping raw KRX bars in Actions cache only."""
from datetime import date,datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo
from pulse import get
from leader_rotation import ROOT,MARKETS,build


def main():
    idx=json.loads((ROOT/'krx_indices.json').read_text())
    days=sorted(idx)[-45:]
    rank=json.loads((ROOT/'kr_flow.json').read_text())
    if (len(days)!=45 or rank.get('status')!='verified' or len(rank['top200'])!=200
        or days[-1]!=rank.get('date') or not 0<=(datetime.now(ZoneInfo('Asia/Seoul')).date()-date.fromisoformat(days[-1])).days<=5):
        raise ValueError('Awaiting aligned KRX dates')
    for m in MARKETS:
        folder=Path('bt-cache')/m
        folder.mkdir(parents=True,exist_ok=True)
        api={'KOSPI':'stk','KOSDAQ':'ksq'}[m]
        for day in days:
            path=folder/(day+'.json')
            if path.exists():
                continue
            raw=get('sto/'+api+'_bydd_trd',day)
            out={}
            for row in raw:
                code=(row.get('ISU_SRT_CD') or row['ISU_CD']).strip().removeprefix('A')
                if len(code)!=6 or not code.isalnum():
                    continue
                if code in out:
                    raise ValueError('Duplicate KRX security')
                try:
                    h,l,c,d,o,v=[int(str(row[k]).replace(',','')) for k in
                        ('TDD_HGPRC','TDD_LWPRC','TDD_CLSPRC','CMPPREVDD_PRC','TDD_OPNPRC','ACC_TRDVAL')]
                except (ValueError,TypeError):
                    continue
                if h>=max(o,c)>=min(o,c)>=l>0 and v>0 and c-d>0:
                    out[code]=[h,l,c,d,o,v]
            if len(out)<350:
                raise ValueError(f'{m} {day} missing or incomplete')
            path.write_text(json.dumps(out,separators=(',',':')))
        for item in folder.glob('????-??-??.json'):
            if item.stem not in days:
                item.unlink()
    data=build()
    path=ROOT/'kr_rotation.json'
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
    temp.replace(path)
    print('Validated KRX rotation',data['date'],[data[m]['history'][data['date']] for m in MARKETS])


if __name__=='__main__':
    main()
