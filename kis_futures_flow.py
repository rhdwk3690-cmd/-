"""KOSPI 200 futures investor flows. Never mix spot turnover with contracts."""
from datetime import datetime
import math
import streamlit as st
from scripts.kis_activity import GROUPS, amount, dated, request
from scripts.kis_quotes import KST, QuoteError
from kis_ui import config, granted, _feed


def parse_futures(items, today):
    rows=[]
    rejected=0
    for day,r in dated(items,today):
        if not any(r.get(k+'_ntby_qty') not in (None,'') for k in GROUPS.values()):
            continue
        qty=[amount(r[k+'_ntby_qty']) for k in GROUPS.values()]
        if not any(qty):
            continue
        index=float(r['bstp_nmix_prpr'])
        if not math.isfinite(index) or not 50<index<5000:
            raise QuoteError('선물 기준지수 확인 대기')
        # Reject spot-like units. Net cash and close-based notional can differ.
        i=max(range(len(qty)),key=lambda j:abs(qty[j]))
        actor_code=list(GROUPS.values())[i]
        cash=r.get(actor_code+'_ntby_tr_pbmn')
        if cash not in (None,'') and abs(qty[i])>=100:
            ratio=amount(cash)*4/(index*qty[i])
            if not 0.1<ratio<4:
                rejected+=1
                continue
        row={'기준일':day,'코스피200':index}
        for actor,n in zip(GROUPS,qty):
            row[actor+'(계약)']=n
            row[actor+'(억원)']=round(n*index/400,2)
        rows.append(row)
    if not rows and rejected:
        raise QuoteError('선물 수급 · 계약 수와 거래대금 단위 대조 대기')
    if not rows:
        raise QuoteError('한투 선물 일별 수급 미게시')
    return sorted(rows,key=lambda x:x['기준일'],reverse=True)[:30]


@st.cache_data(ttl=180,max_entries=8,show_spinner=False)
def _daily(version,day,_cfg):
    # 2001 supplies the reference index. K2I/F001 selects futures investor data.
    stamp=day.strftime('%Y%m%d')
    params=dict(FID_COND_MRKT_DIV_CODE='U',FID_INPUT_ISCD='2001',
                FID_INPUT_ISCD_1='K2I',FID_INPUT_ISCD_2='F001',
                FID_INPUT_DATE_1=stamp,FID_INPUT_DATE_2=stamp)
    try:
        body=request(_feed(version),_cfg[0],_cfg[1],'market',params)
        if not body.get('output'):
            return None,'선물 수급 · 한투 일별 응답 없음'
        rows=parse_futures(body['output'],day)
        return (rows,None,datetime.now(KST)),''
    except QuoteError as e:
        return None,str(e)
    except (KeyError,ValueError,TypeError,ArithmeticError):
        return None,'선물 계약 수·기준일 대조 대기'


def read_futures():
    cfg=config()
    if not granted(cfg) or st.session_state.get('portal_snapshot'):
        return None,''
    from scripts.kis_close import broker_day
    from datetime import date
    return _daily(cfg[-1],date.fromisoformat(broker_day(datetime.now(KST))),cfg)
