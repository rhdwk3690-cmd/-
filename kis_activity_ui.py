"""One rate-limited cache per server credential version, isolated from official data."""
from threading import Lock
from datetime import datetime
from time import monotonic
import pandas as pd
import streamlit as st
from scripts.kis_activity import fetch,request,MARKETS,GROUPS
from scripts.kis_quotes import KST,QuoteError,market_window
from kis_ui import config,granted,_feed

@st.cache_resource(show_spinner=False,max_entries=1)
def _book(version):
    return {},Lock()

def read(kind,symbol=''):
    from dashboard_quality import saved
    cfg=config()
    if not granted(cfg):return None
    book,lock=_book(cfg[-1])
    with lock:
        now=datetime.now(KST)
        active=market_window(now)
        cache=(kind,symbol)
        data,until,error=book.get(cache,(None,0,''))
        if monotonic()<until and (error or not data or (now.date()==data[2].date() and active==market_window(data[2]))):
            return data,error
        ttl={'rank':60,'market':180,'funds':1800,'stock':600}[kind] if active else 900
        try:
            reference={}
            if kind=='market':reference=saved('krx_indices')
            if kind=='funds':
                import kofia_runtime
                reference=kofia_runtime.current()['history']
            def call(*args):
                return request(_feed(cfg[-1]),cfg[0],cfg[1],*args)
            rows,day=fetch(call,kind,symbol,now,reference)
            data=(rows,day,datetime.now(KST))
            error=''
        except QuoteError as e:
            error=str(e)
        except Exception:
            error='한투 응답 형식·단위 확인 대기'
        if len(book)>280:book.pop(next(iter(book)))
        book[cache]=(data,monotonic()+(65 if error else ttl),error)
        return data,error

def table(rows,key,title):
    df=pd.DataFrame(rows)
    st.dataframe(df,hide_index=True,width='stretch',height=min(360,42+36*len(df)))
    st.download_button(title+' CSV',df.to_csv(index=False).encode('utf-8-sig'),
                       key+'.csv','text/csv',key='export_'+key,on_click='ignore')

def result(value):
    data,issue=value
    if issue:st.caption(issue+(' · 이전 수신값 표시' if data else ''))
    return data

@st.fragment(run_every=90)
def flows(code=None):
    if not granted(config()):return
    if code is not None:
        from dashboard_quality import saved
        if code not in {x.get('ticker') for x in saved('kr_flow').get('top200',[])}:return
    with st.container(border=True):
        st.markdown('**한투 · 일별 순매수**')
        history=[]
        for name in ([code] if code else MARKETS):
            value=read('stock' if code else 'market',name)
            if value[1]:st.caption(f'{name} · {value[1]}'+(' · 이전 수신값 표시' if value[0] else ''))
            data=value[0]
            if not data:continue
            rows,_,stamp=data
            top=rows[0]
            st.caption(f"{name}　{top['기준일']} 기준 · {stamp:%m/%d %H:%M} 조회 · 억원")
            for col,k in zip(st.columns(3),GROUPS):
                col.metric(k,format(top[k],'+,.2f' if code else '+,.1f'))
            history.extend([dict(시장=name,**r) if not code else r for r in rows])
        if history:
            st.caption('한투 일별 게시값 · 당일 집계 전에는 직전 자료 표시 · KRX 수급 파일과 별도')
            with st.expander('일별 순매수 내역 · 억원'):
                table(sorted(history,key=lambda x:x['기준일'],reverse=True),
                      'kis_net_'+(code or 'market'),'순매수 내역')

@st.fragment(run_every=180)
def money_line():
    import kofia_runtime
    try:
        obj=kofia_runtime.display()
        last=obj['history'][-1]
        dep,cred=last['deposit_million_krw']/100,last['credit_million_krw']/100
        origin='한투' if obj.get('status')=='kis_crosschecked' else '금투협'
        st.caption(f"{last['date']} 증시 자금 · {origin} · 예탁금 {dep:,.0f}억 · 신용융자 {cred:,.0f}억 · 신용/예탁 {100*cred/dep:.2f}%")
    except (OSError,KeyError,ValueError,TypeError,IndexError,ArithmeticError):
        st.caption('증시 자금 대조 대기')

@st.fragment(run_every=180)
def funds():
    import kofia_runtime
    try:
        obj=kofia_runtime.display()
        rows=[{'기준일':r['date'],'예탁금':r['deposit_million_krw']/100,'신용융자':r['credit_million_krw']/100,
               '출처':'한투' if r['date']>obj.get('official_through',obj['latest_date']) else '금투협 FreeSIS'}
              for r in reversed(obj['history'][-30:])]
    except (OSError,KeyError,ValueError,TypeError):
        st.caption('증시 자금 자료 확인 대기')
        return
    if not rows:return
    with st.container(border=True):
        st.markdown('**증시 자금 · 투자자예탁금과 신용융자**')
        st.caption(f"{rows[0]['기준일']} 기준 · {kofia_runtime.source_label(obj)} · 억원")
        for col,k in zip(st.columns(2),('예탁금','신용융자')):
            delta=f"{rows[0][k]-rows[1][k]:+,.1f}" if len(rows)>1 else None
            col.metric(k,f"{rows[0][k]:,.1f}",delta,delta_color='off')
        st.caption(f"신용융자 / 예탁금 {100*rows[0]['신용융자']/rows[0]['예탁금']:.2f}% · 직전 게시일 대비 · 지수와 발표 시점이 다릅니다.")
        with st.expander('예탁금·신용융자 내역 · 억원'):
            table(rows,'kis_funds','증시 자금')

@st.cache_data(ttl=65,max_entries=3,show_spinner='장 마감 순위 확인 중 · 가격대별 거래대금을 대조합니다.')
def _expand(version,day,rows,_cfg):
    from scripts.kis_activity import expanded_rank
    def call(*args):
        return request(_feed(version),_cfg[0],_cfg[1],*args)
    book,lock=_book(version)
    with lock:
        cached=book.get(('verified',day))
        if cached and cached[0][:30]==rows and monotonic()<cached[1]:
            return cached[0],''
    try:
        verified=expanded_rank(call,rows,day,datetime.now(KST))
        with lock:
            for old in [k for k in book if k[0]=='verified']:
                book.pop(old)
            book['verified',day]=verified,monotonic()+3600,''
        return verified,''
    except QuoteError as exc:
        return rows,str(exc)
    except Exception:
        return rows,'가격대별 순위 형식 확인 대기'

@st.fragment(run_every=60)
def ranking():
    if not granted(config()):return
    value=read('rank')
    data=result(value)
    if not data:return
    rows,day,stamp=data
    cfg=config()
    now=datetime.now(KST)
    if day and not value[1] and len(rows)==30 and not market_window(now) and not market_window(stamp):
        rows,issue=_expand(cfg[-1],day,rows,cfg)
        if issue:st.caption(issue)
        elif len(rows)==200:st.caption('장 마감 후 가격대별 합산 · 전체 상위 30개와 200위 경계 대조')
    st.markdown(f'**한투 거래대금 상위 {len(rows)}개**')
    status=f'1위 일봉 대조 {day}' if day else '기준일 미확인 · 조회 시각과 거래일은 다를 수 있습니다'
    st.caption(f'{status} · {stamp:%m/%d %H:%M} 조회 · KRX 시장 · ETF·ETN 제외 요청')
    if len(rows)<200:st.caption(f'한투가 반환한 {len(rows)}개만 표시합니다. 전체 TOP200은 KRX 순위에서 확인하세요.')
    term=st.text_input('한투 순위 검색',placeholder='종목명 또는 코드',key='kis_find').strip().casefold()
    shown=[{'순위':i,'종목명':r['종목명'],'거래대금(억원)':round(r['거래대금(원)']/1e8,2),**r}
           for i,r in enumerate(rows,1) if term in (r['종목명']+r['종목코드']).casefold()]
    if shown:
        table(shown,'kis_rank','거래대금 순위')
        st.caption(' · '.join(f"{i}위 {r['종목명']} {r['거래대금(원)']/1e8:,.1f}억" for i,r in enumerate(rows[:3],1)))
    else:st.caption('한투 응답 범위에 일치하는 종목이 없습니다.')
