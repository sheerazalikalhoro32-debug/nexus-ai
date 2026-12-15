import os, time, secrets, sqlite3
from typing import Optional
from pathlib import Path
import ccxt
import pandas as pd
from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel, Field
from dotenv import load_dotenv

load_dotenv()
APP_TOKEN = os.getenv("APP_TOKEN", "")
KEY = os.getenv("BINANCE_API_KEY", "")
SECRET = os.getenv("BINANCE_API_SECRET", "")
TESTNET = os.getenv("BINANCE_TESTNET", "true").lower() == "true"
DEFAULT_SYMBOL = os.getenv("DEFAULT_SYMBOL", "BTC/USDT")
TIMEFRAME = os.getenv("TIMEFRAME", "5m")
MAX_USDT = float(os.getenv("MAX_TRADE_USDT", "10"))
LEVERAGE = int(os.getenv("LEVERAGE", "1"))
DB = os.getenv("DB_PATH", "/tmp/nexus_history.db")
app = FastAPI(title="NEXUS AI", version="3.0")

@app.get("/")
def root():
    return {"name":"NEXUS AI API","ok":True,"health":"/health","docs":"/docs","signal":"/api/signal"}
pending = {}

def db():
    con=sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS trades(
      id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, symbol TEXT, side TEXT,
      amount REAL, entry REAL, stop_loss REAL, take_profit REAL, status TEXT, order_id TEXT)""")
    con.commit()
    return con

def auth(token):
    if not APP_TOKEN or not secrets.compare_digest(token or "", APP_TOKEN):
        raise HTTPException(401, "Invalid APP_TOKEN")

def exchange(private=False):
    cfg={"enableRateLimit":True,"options":{"defaultType":"future"}}
    if private:
        if not KEY or not SECRET: raise HTTPException(400,"Set Binance Futures TESTNET API keys in cloud environment")
        cfg.update(apiKey=KEY,secret=SECRET)
    ex=ccxt.binanceusdm(cfg)
    if TESTNET: ex.set_sandbox_mode(True)
    return ex

def analyze(symbol):
    if not TESTNET: raise HTTPException(403,"This package only permits Testnet")
    ex=exchange()
    try: rows=ex.fetch_ohlcv(symbol,timeframe=TIMEFRAME,limit=150)
    except Exception as e: raise HTTPException(502,f"Market data error: {e}")
    d=pd.DataFrame(rows,columns=["ts","open","high","low","close","volume"])
    d["ema9"]=d.close.ewm(span=9).mean(); d["ema21"]=d.close.ewm(span=21).mean()
    delta=d.close.diff(); gain=delta.clip(lower=0).rolling(14).mean(); loss=(-delta.clip(upper=0)).rolling(14).mean()
    rs=gain/loss.replace(0,float("nan")); d["rsi"]=100-(100/(1+rs))
    macd=d.close.ewm(span=12).mean()-d.close.ewm(span=26).mean(); sig=macd.ewm(span=9).mean()
    last=d.iloc[-1]; score=0; reasons=[]
    if last.ema9>last.ema21: score+=1; reasons.append("EMA9 above EMA21")
    else: score-=1; reasons.append("EMA9 below EMA21")
    if macd.iloc[-1]>sig.iloc[-1]: score+=1; reasons.append("MACD positive")
    else: score-=1; reasons.append("MACD negative")
    if pd.notna(last.rsi):
        if 50<last.rsi<70: score+=1; reasons.append("RSI bullish range")
        elif 30<last.rsi<50: score-=1; reasons.append("RSI bearish range")
        else: reasons.append("RSI caution zone")
    direction="LONG" if score>=2 else "SHORT" if score<=-2 else "WAIT"
    price=float(last.close)
    # Illustrative volatility-based levels; not guaranteed execution/risk protection.
    recent_range=float((d.high-d.low).tail(14).mean())
    distance=max(recent_range,price*0.002)
    sl=price-distance if direction=="LONG" else price+distance if direction=="SHORT" else None
    tp=price+distance*1.5 if direction=="LONG" else price-distance*1.5 if direction=="SHORT" else None
    return {"symbol":symbol,"timeframe":TIMEFRAME,"price":price,"entry":price,
      "stop_loss":sl,"take_profit":tp,"risk_reward":1.5 if direction!="WAIT" else None,
      "rsi":round(float(last.rsi),2) if pd.notna(last.rsi) else None,
      "direction":direction,"confidence_estimate":min(85,50+abs(score)*12) if direction!="WAIT" else 50,
      "reasons":reasons,"candle_time":int(last.ts),
      "warning":"Indicator estimate only. SL/TP values are estimates; this starter does not place protective exit orders."}

class Approval(BaseModel):
    signal_id:str
    usdt_size:float=Field(gt=0,le=MAX_USDT)
    confirm:bool=False

@app.get("/health")
def health(): return {"ok":True,"testnet":TESTNET,"version":"3.0"}

@app.get("/api/signal")
def signal(symbol:str=DEFAULT_SYMBOL,x_app_token:Optional[str]=Header(default=None)):
    auth(x_app_token)
    if not TESTNET: raise HTTPException(403,"Live trading disabled")
    result=analyze(symbol)
    sid=secrets.token_urlsafe(16); pending[sid]={"signal":result,"created":time.time()}
    result["signal_id"]=sid
    return result

@app.post("/api/approve")
def approve(req:Approval,x_app_token:Optional[str]=Header(default=None)):
    auth(x_app_token)
    if not req.confirm: raise HTTPException(400,"Explicit confirmation required")
    item=pending.pop(req.signal_id,None)
    if not item or time.time()-item["created"]>300: raise HTTPException(400,"Signal expired")
    sig=item["signal"]
    if sig["direction"]=="WAIT": raise HTTPException(400,"Signal is WAIT")
    if not TESTNET: raise HTTPException(403,"Live trading disabled")
    ex=exchange(private=True)
    amount=float(ex.amount_to_precision(sig["symbol"],req.usdt_size/sig["price"]))
    side="buy" if sig["direction"]=="LONG" else "sell"
    try:
        ex.set_leverage(LEVERAGE,sig["symbol"])
        order=ex.create_order(sig["symbol"],"market",side,amount)
        con=db()
        con.execute("INSERT INTO trades(created,symbol,side,amount,entry,stop_loss,take_profit,status,order_id) VALUES(?,?,?,?,?,?,?,?,?)",
          (time.time(),sig["symbol"],side,amount,sig["price"],sig["stop_loss"],sig["take_profit"],"SUBMITTED_TESTNET",str(order.get("id",""))))
        con.commit(); con.close()
    except Exception as e: raise HTTPException(502,f"Testnet order error: {e}")
    return {"submitted":True,"environment":"TESTNET","side":side,"symbol":sig["symbol"],
      "amount":amount,"entry_estimate":sig["price"],"stop_loss_estimate":sig["stop_loss"],
      "take_profit_estimate":sig["take_profit"],"warning":"Protective SL/TP orders are not placed by this starter."}

@app.get("/api/history")
def history(x_app_token:Optional[str]=Header(default=None)):
    auth(x_app_token)
    con=db(); rows=con.execute("SELECT id,created,symbol,side,amount,entry,stop_loss,take_profit,status,order_id FROM trades ORDER BY id DESC LIMIT 100").fetchall(); con.close()
    return {"trades":[{"id":r[0],"created":r[1],"symbol":r[2],"side":r[3],"amount":r[4],"entry":r[5],"stop_loss_estimate":r[6],"take_profit_estimate":r[7],"status":r[8],"order_id":r[9]} for r in rows]}
