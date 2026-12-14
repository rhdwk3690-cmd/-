"""Free delayed market snapshot experiment; not streaming or official real-time data."""
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
import yfinance as yf

TICKERS = {"KOSPI":"^KS11","KOSDAQ":"^KQ11","S&P500":"^GSPC","NASDAQ":"^IXIC","USD/KRW":"KRW=X","WTI":"CL=F","BRENT":"BZ=F","US10Y":"^TNX","VIX":"^VIX"}
OUTPUT=Path(__file__).resolve().parents[1] / 'data' / 'market_snapshot.json'

def main():
    now=datetime.now(timezone.utc)
    previous=json.loads(OUTPUT.read_text(encoding='utf8')).get('markets',{}) if OUTPUT.exists() else {}
    records={}
    fresh=0
    for name,ticker in TICKERS.items():
        try:
            frame=yf.download(ticker,period='10d',interval='1d',progress=False,auto_adjust=False,threads=False)
            if isinstance(frame.columns,pd.MultiIndex): frame.columns=frame.columns.get_level_values(0)
            close=pd.to_numeric(frame['Close'],errors='coerce').dropna()
            if len(close)<2: raise ValueError('less than two valid closes')
            dt=pd.Timestamp(close.index[-1]); date=dt.strftime('%Y-%m-%d')
            if date<previous.get(name,{}).get('price_date','') or not all(math.isfinite(x) and x>0 for x in close.iloc[-2:]):
                raise ValueError('invalid or regressive price')
            records[name]={"ticker":ticker,"price":round(float(close.iloc[-1]),5),"change_pct":round(float((close.iloc[-1]/close.iloc[-2]-1)*100),3),"price_date":date,"source":"Yahoo Finance (daily close)","status":"daily_close"}
            fresh+=1
        except Exception:
            old=previous.get(name,{})
            if old.get('status')=='daily_close' and old.get('ticker')==ticker:
                records[name]=dict(old,refresh_failed=True)
            else:
                records[name]={"ticker":ticker,"status":"error","error":"가격 조회 대기"}
    if not fresh:
        raise RuntimeError('No refreshed market prices; kept previous snapshot')
    data={"collected_at_utc":now.isoformat(),"collected_at_kst":now.astimezone(ZoneInfo('Asia/Seoul')).isoformat(),"markets":records,"notice":"Delayed daily closing price snapshot, not real-time ticks. A successful collection does not imply current trading day data."}
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    OUTPUT.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Saved', OUTPUT, 'successes:',fresh)

if __name__=='__main__':main()
