"""Read KRX CSV deliveries only. No outbound calls or public file writes."""
from datetime import date
from pathlib import Path
import re

from krx_market_csv import MARKETS, UNITS, bundle
from krx_csv_flow import build

ROLES=(*MARKETS,'외국인','기관합계','개인')
SLUGS=('kospi','kosdaq','kospi200','foreign','institution','individual')
MAX_SIZE=5_000_000


def suggest(filename, day):
    name=Path(filename).stem.replace(' ','').lower()
    check_day(name,day)
    if '외국인합계' in name or '기타외국인' in name:
        raise ValueError('기타외국인이 섞이지 않도록 외국인 단독 자료를 선택하세요.')
    hits={i for i in range(len(ROLES))
          if any(s in name for s in (ROLES[i].replace(' ',''),SLUGS[i]))}
    if '코스피200' in name or 'kospi200' in name:
        hits.discard(0)
        hits.add(2)
    return ROLES[hits.pop()] if len(hits)==1 else None


def check_day(name,day):
    date.fromisoformat(day)
    dates=re.findall(r'(?<![0-9])20[0-9]{2}[-_.]?[01][0-9][-_.]?[0-3][0-9](?![0-9])',name)
    if any(re.sub('[^0-9]','',x)!=day.replace('-','') for x in dates):
        raise ValueError('파일명과 KRX 순위 기준일이 다릅니다.')


def compile_files(rank, files, unit):
    if rank.get('status')!='verified' or rank.get('date_quality')!='official_requested_date':
        raise ValueError('KRX 공식 거래일과 TOP200 종목 확인이 필요합니다.')
    day=rank['date']
    if not files or len(files)>6 or set(files)-set(ROLES):
        raise ValueError('현물·선물 또는 종목별 원본을 선택하세요.')
    if len(set(files.values()))!=len(files):
        raise ValueError('중복 파일입니다. 시장과 투자자를 다시 확인하세요.')
    if any(not 0<len(raw)<=MAX_SIZE for raw in files.values()):
        raise ValueError('빈 파일이거나 5MB를 초과했습니다.')
    markets={role:raw for role,raw in files.items() if role in MARKETS}
    stocks=[files[k] for k in ROLES[3:] if k in files]
    if stocks and not set(ROLES[3:5]).issubset(files):
        raise ValueError('종목별 자료는 외국인과 기관합계 두 파일이 필요합니다.')
    result={}
    if markets:
        result['krx_markets']=bundle(day,markets,unit)
    if stocks:
        result['krx_import']=build(rank,stocks)
    return result


def read_private_delivery(root,rank,unit):
    """Operator-configured *private* installations only. The date folder is a contract.
    READY is placed last by the data recipient, after all same-date files are closed.
    """
    day=rank['date']
    if date.fromisoformat(day).isoformat()!=day or unit not in UNITS:
        raise ValueError('기준일 또는 수신 금액 단위 오류')
    base=Path(root)
    if not base.is_absolute() or not base.is_dir():
        raise ValueError('KRX 수신 폴더를 확인하세요.')
    folder=base/day
    if folder.is_symlink():raise ValueError('연결 폴더 사용 불가')
    marker=folder/'READY'
    if not marker.is_file() or marker.is_symlink():return {}
    stamp=marker.stat().st_mtime_ns
    files={}
    for role,name in zip(ROLES,SLUGS):
        p=folder/(name+'.csv')
        if not p.exists():continue
        if p.is_symlink() or not p.is_file() or p.stat().st_mtime_ns>stamp:
            raise ValueError('공급 파일 갱신 중입니다. 완료 표시를 다시 확인하세요.')
        with p.open('rb') as src:
            files[role]=src.read(MAX_SIZE+1)
    result=compile_files(rank,files,unit)
    if 'krx_import' in result:
        result['krx_import']['source']='KRX 전용 수신 폴더 · 제공 파일 기준'
    if marker.stat().st_mtime_ns!=stamp:raise ValueError('수신 중 파일이 변경됐습니다.')
    return result
