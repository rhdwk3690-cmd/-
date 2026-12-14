"""Independent calculation and gating checks. No network requests."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from krx_technicals import metrics,breadth50
import pandas as pd
from stock_analysis_ui import dmi_snapshot
from opportunity_ui import assemble,evaluate,BOTH,R60,R20,GROWTH,VOL
from dashboard_quality import saved

def validate():
    sessions=[{'rise':[0,0,100+i,1],'slip':[0,0,100+i if i<50 else 50,1 if i<50 else -99 if i==50 else 0],
               'flat':[0,0,100,0],'split':[0,0,10,1],'gap':[0,0,10,0]} for i in range(55)]
    del sessions[12]['gap']
    assert breadth50(sessions)==dict(valid=3,above=1,prior=2,active=5)
    closes=[1000+2*i+(i%7)*9 for i in range(90)]
    bars=[[v+8,v-9,v,v-closes[i-1] if i else 0] for i,v in enumerate(closes)]
    idx=[100+0.1*i for i in range(90)]
    raw=metrics(bars,idx)
    other=dmi_snapshot(pd.DataFrame(bars,columns=['High','Low','Close','Change']))
    for key,ref in [('plus','plus_di'),('minus','minus_di'),('atr_pct','atr_pct'),('adx','adx')]:
        assert abs(raw[key]-other[ref])<1e-8
    for n in (20,60):
        expect=100*(closes[-1]/closes[-1-n]-idx[-1]/idx[-1-n])
        assert abs(raw['rs'+str(n)]-expect)<1e-9
    assert 'issue' in metrics(bars[:-1]+[None],idx)
    assert 'issue' in metrics(bars[:-1]+[[1500,1400,1450,2]],idx)
    rank=saved('kr_flow')
    signal=saved('kr_top_technicals')
    indices=saved('krx_indices')
    dart=saved('kr_dart_quarters')
    if not signal or rank.get('date')!=signal.get('date') or max(indices)!=signal.get('date'):
        print('PASS math; awaiting aligned data')
        return
    frame=assemble(rank,indices,signal,dart)
    assert len(frame)==200
    view,counts=evaluate(frame,BOTH,R60,20,0)
    assert counts==sorted(counts,reverse=True)
    ok=view[view['판정']=='충족']
    assert (ok['ADX']>=20).all() and (ok[R60]>0).all() and (ok['+DI']>ok['-DI']).all()
    assert (ok['추세 자료']=='확인').all()
    enhanced,checks=evaluate(frame,BOTH,R60,20,0,dual=True,absolute=True,margin=True)
    selected=enhanced[enhanced['판정']=='충족']
    assert checks[-1]==len(selected)<=len(ok)
    assert (selected[[R20,R60,'20일 수익률(%)','이익률 QoQ(%p)','이익률 YoY(%p)']]>0).all().all()
    missing_margin=frame.copy()
    missing_margin['이익률 YoY(%p)']=float('nan')
    assert not evaluate(missing_margin,GROWTH[-1],R20,0,0,margin=True)[1][-1]
    print('PASS dual RS, earnings margins, positive price trend',len(selected))
    vol,c=evaluate(frame,GROWTH[-1],R60,0,3)
    assert (vol.loc[vol['판정']=='충족',VOL]<=3).all()
    equality=frame.copy()
    equality['+DI']=equality['-DI']
    assert not evaluate(equality,GROWTH[-1],R60,0,0)[1][-1]
    equality=frame.copy()
    equality[R60]=0.
    assert not evaluate(equality,GROWTH[-1],R60,0,0)[1][-1]
    for changes in [dict(date='1999-01-01'),dict(days=[]),dict(rows={})]:
        try: assemble(rank,indices,{**signal,**changes},dart)
        except ValueError: pass
        else: raise AssertionError('invalid signal accepted')
    print('PASS data',rank['date'],counts)
    print(frame['추세 자료'].value_counts())
    print(ok[['종목코드','종목명',R60,'ADX',VOL]].sort_values(R60,ascending=False).round(2).head(3))

if __name__=='__main__': validate()
