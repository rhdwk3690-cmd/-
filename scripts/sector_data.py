"""KRX industry indices with dated reference totals, no secondary price feed."""
from datetime import date,datetime
from pathlib import Path
import json
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]/'data'
COMMON='음식료·담배 섬유·의류 종이·목재 화학 제약 비금속 금속 기계·장비 전기전자 의료·정밀기기 운송장비·부품 유통 건설 운송·창고 통신 금융 일반서비스 오락·문화'.split()+['IT 서비스']
SECTORS={
    'KOSPI': COMMON+['전기·가스','부동산'],
    'KOSDAQ': COMMON+['출판·매체복제','기타제조'],
    'KRX':['KRX '+x for x in '자동차 반도체 헬스케어 은행 에너지화학 철강 방송통신 건설 증권 기계장비 보험 운송 경기소비재 필수소비재 K콘텐츠 정보기술 유틸리티'.split()]
}


def validated(row):
    for m,names in SECTORS.items():
        series=row[m]
        if set(series)!=set(names+['시장']) or any(type(v)!=int or not 0<v<=series['시장'] for v in series.values()):
            raise ValueError('Invalid sector turnover '+m)
    if row['KRX']['시장']!=row['KOSPI']['시장']+row['KOSDAQ']['시장']:
        raise ValueError('Invalid market total')
    return row


def fetch(day,prices,loader):
    result={}
    for m,labels in SECTORS.items():
        items=loader('idx/'+m.lower()+'_dd_trd',day)
        if not items:
            return None
        by_name={x['IDX_NM'].strip():x for x in items}
        if len(by_name)!=len(items):
            raise ValueError('Duplicated KRX series')
        series={name:int(by_name[name]['ACC_TRDVAL']) for name in labels}
        if m=='KRX':
            series['시장']=result['KOSPI']['시장']+result['KOSDAQ']['시장']
        else:
            ref=by_name[{'KOSPI':'코스피','KOSDAQ':'코스닥'}[m]]
            if float(ref['CLSPRC_IDX'])!=prices[m][0] or int(ref['ACC_TRDVOL'])!=prices[m][2]:
                raise ValueError('KRX index mismatch '+day)
            series['시장']=int(ref['ACC_TRDVAL'])
        result[m]=series
    return validated(result)


def collect(idx,old,loader):
    days=sorted(idx)[-31:]
    if len(days)<31:
        raise ValueError('short history')
    current={}
    for d in reversed(days):
        if len(current)==30:
            break
        r=validated(old[d]) if d in old else fetch(d,idx[d],loader)
        if r is None:
            if d==days[-1]:
                print('::warning::Sector turnover not received for latest session '+d,flush=True)
                continue
            raise ValueError('Missing KRX day '+d)
        current[d]=r
        print('checked',d,flush=True)
    if len(current)!=30 or (old and max(current)<max(old)):
        raise ValueError('short or regressing sector history')
    return {d:current[d] for d in sorted(current)}


def save(path,payload):
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n',encoding='utf-8')
    temp.replace(path)


def main():
    from pulse import get
    idx=json.loads((ROOT/'krx_indices.json').read_text())
    if not 0<=(datetime.now(ZoneInfo('Asia/Seoul')).date()-date.fromisoformat(max(idx))).days<=5:
        raise ValueError('Stale index calendar')
    path=ROOT/'kr_sectors.json'
    prior=json.loads(path.read_text()) if path.exists() else {}
    history=collect(idx,prior.get('history',{}),get)
    save(path,dict(source='KRX Open API',date=max(history),history=history))


if __name__=='__main__':
    main()
