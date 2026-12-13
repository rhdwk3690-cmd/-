"""Optional read-only comparison. Only pass/fail and date are printed."""
import json
import os
from pathlib import Path
from datetime import datetime
from scripts.data_portal import Client,HISTORY,KST,PortalError,compare,read_day,ready_day

def main():
    key=os.environ.get('DATA_GO_KR_SERVICE_KEY','')
    if not key:
        print('::notice::Portal live comparison pending. No DATA_GO_KR_SERVICE_KEY configured.')
        return
    root=Path(__file__).resolve().parents[1]/'data'
    base={k:json.loads((root/(k+'.json')).read_text()) for k in ['kr_flow',*HISTORY]}
    end=ready_day(datetime.now(KST)).isoformat()
    common=sorted(d for d in set.intersection(*(set(base[k]) for k in HISTORY)) if d<=end)
    if not common:raise PortalError('비교할 공통 거래일 없음')
    day=common[-1]
    snapshot=read_day(Client(key),day)
    if not snapshot:raise PortalError('주식 자료 대기')
    checks=compare(snapshot,base)
    print('Live comparison passed',day,', '.join(checks))
    if 'TOP200' not in checks: print('::notice::Different date for TOP200. Ranking comparison pending.')

if __name__=='__main__':
    try:main()
    except PortalError as e:raise SystemExit(str(e)) from None
    except Exception:raise SystemExit('Portal schema or coverage check failed') from None
