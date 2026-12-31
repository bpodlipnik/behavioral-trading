#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Configurable behavioral trading research. Run with --help for usage."""
from dataclasses import asdict, dataclass, fields
from pathlib import Path
import argparse
import json
import math
import os
import re
import smtplib
import sys
from email.message import EmailMessage
from numbers import Real
import numpy as np
import pandas as pd
import yfinance as yf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

__version__ = "3.3.0"


@dataclass
class Config:
    ticker: str
    period: str = "5y"
    entry_price: float | None = None
    shares: float | None = None
    currency: str | None = None
    atr_stop_multiple: float = 3.0
    max_drawdown_limit: float = 0.25
    transaction_cost_bps: float = 10.0
    mc_paths: int = 10000
    mc_days: int = 252
    seed: int = 42
    output_dir: str | None = None
    include_fundamentals: bool = True
    send_email: bool = False

    def __post_init__(self):
        if not isinstance(self.ticker,str) or not re.fullmatch(r"[A-Za-z0-9^][A-Za-z0-9.^=:_-]{0,63}",self.ticker):
            raise ValueError("Genau einen gültigen Ticker angeben, z. B. MSFT, SAP.DE, ^GSPC oder BTC-USD.")
        self.ticker=self.ticker.upper()
        if not isinstance(self.period,str) or not self.period.strip():
            raise ValueError("Zeitraum darf nicht leer sein.")
        for name in ("entry_price","shares","atr_stop_multiple"):
            value=getattr(self,name)
            if value is None and name in ("entry_price","shares"): continue
            if isinstance(value,bool) or not isinstance(value,Real) or not math.isfinite(value) or value<=0:
                raise ValueError(f"{name} muss endlich und größer als 0 sein.")
        if self.shares is not None and self.entry_price is None:
            raise ValueError("Stückzahl benötigt einen Referenz-Einstieg (--entry-price).")
        for name,upper in (("max_drawdown_limit",1),("transaction_cost_bps",10000)):
            value=getattr(self,name)
            if isinstance(value,bool) or not isinstance(value,Real) or not math.isfinite(value):
                raise ValueError(f"{name} muss eine endliche Zahl sein.")
            if not (0<value<upper if name=="max_drawdown_limit" else 0<=value<upper):
                raise ValueError(f"{name} liegt außerhalb des zulässigen Bereichs.")
        for name in ("mc_paths","mc_days","seed"):
            value=getattr(self,name)
            if isinstance(value,bool) or not isinstance(value,int) or value<(0 if name=="seed" else 1):
                raise ValueError(f"{name} muss eine {'nichtnegative' if name=='seed' else 'positive'} ganze Zahl sein.")
        for name in ("include_fundamentals","send_email"):
            if not isinstance(getattr(self,name),bool): raise ValueError(f"{name} muss true oder false sein.")
        if self.currency is not None and (not isinstance(self.currency,str) or not re.fullmatch(r"[A-Za-z]{3}",self.currency)):
            raise ValueError("Währung als dreistelligen Code angeben, z. B. EUR oder USD.")
        if self.currency: self.currency=self.currency.upper()
        if self.output_dir is not None and (not isinstance(self.output_dir,str) or not self.output_dir.strip()):
            raise ValueError("Ausgabeverzeichnis muss ein nichtleerer Pfad sein.")


def ticker_slug(ticker):
    return re.sub(r"[^a-z0-9._-]","_",ticker.lower()).strip("._") or "instrument"


def parse_config(argv=None):
    parser=argparse.ArgumentParser(description="Behavioral Trading: konfigurierbare Long/Flat-Analyse eines Instruments.",argument_default=argparse.SUPPRESS)
    parser.add_argument("--version",action="version",version=f"%(prog)s {__version__}")
    parser.add_argument("--config",type=Path,help="JSON-Konfiguration; Kommandozeilenwerte haben Vorrang")
    parser.add_argument("--ticker",help="Ticker des Datenanbieters (Pflicht, sofern nicht in JSON)")
    parser.add_argument("--period",help="Historie, z. B. 5y oder 10y (Standard: 5y)")
    parser.add_argument("--entry-price",type=float,help="Optionaler Referenz-Einstieg in Kurswährung")
    parser.add_argument("--shares",type=float,help="Optionale Stückzahl für Gewinn/Verlust in Kurswährung")
    parser.add_argument("--currency",help="Optionale Kurswährung, z. B. EUR; überschreibt Anbieterangabe")
    parser.add_argument("--output-dir",help="Ausgabeverzeichnis (Standard: output/<ticker>)")
    parser.add_argument("--atr-stop-multiple",type=float)
    parser.add_argument("--drawdown-limit",dest="max_drawdown_limit",type=float,help="Anteil, z. B. 0.25")
    parser.add_argument("--cost-bps",dest="transaction_cost_bps",type=float,help="Kosten pro Kauf/Verkauf in Basispunkten")
    parser.add_argument("--mc-paths",type=int)
    parser.add_argument("--mc-days",type=int)
    parser.add_argument("--seed",type=int)
    parser.add_argument("--no-fundamentals",dest="include_fundamentals",action="store_false",help="Fundamental-Snapshot überspringen, z. B. für Indizes/Krypto")
    parser.add_argument("--email",dest="send_email",action="store_true",help="Bericht über BT_SMTP_*/BT_EMAIL_* senden")
    values=vars(parser.parse_args(argv)); config_path=values.pop("config",None); loaded={}
    try:
        if config_path is not None:
            loaded=json.loads(config_path.read_text(encoding="utf-8"))
            if not isinstance(loaded,dict): raise ValueError("JSON-Konfiguration muss ein Objekt sein.")
            unknown=set(loaded)-{field.name for field in fields(Config)}
            if unknown: raise ValueError("Unbekannte Konfigurationsfelder: "+", ".join(sorted(unknown)))
        loaded.update(values)
        if "ticker" not in loaded: raise ValueError("Ticker mit --ticker oder in der JSON-Konfiguration angeben.")
        return Config(**loaded)
    except (OSError,ValueError,TypeError) as error:
        parser.error(str(error))

def prices(cfg):
    d = yf.download(cfg.ticker, period=cfg.period, auto_adjust=True, progress=False)
    if d.empty: raise RuntimeError("Keine Kursdaten erhalten.")
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    columns = ["Open", "High", "Low", "Close", "Volume"]
    if not d.columns.is_unique or not set(columns).issubset(d.columns):
        raise RuntimeError("Kursdaten enthalten fehlende oder mehrdeutige OHLCV-Spalten.")
    if not isinstance(d.index, pd.DatetimeIndex) or d.index.hasnans or d.index.has_duplicates:
        raise RuntimeError("Kursdaten benötigen eindeutige, gültige Handelstage.")
    d = d[columns].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
    d = d.dropna().sort_index()
    if d.empty:
        raise RuntimeError("Keine gültigen Kursdaten nach Datenbereinigung erhalten.")
    if (d[["Open", "High", "Low", "Close"]] <= 0).any().any() or (d.Volume < 0).any():
        raise RuntimeError("Kursdaten enthalten unzulässige Preise oder Volumina.")
    if (d.High < d[["Open", "Close", "Low"]].max(axis=1)).any() or (d.Low > d[["Open", "Close"]].min(axis=1)).any():
        raise RuntimeError("Kursdaten enthalten widersprüchliche Tageshöchst-/Tagestiefstkurse.")
    return d

def indicators(d):
    x=d.copy(); c=x.Close.astype(float)
    x["SMA20"]=c.rolling(20).mean(); x["SMA50"]=c.rolling(50).mean(); x["SMA200"]=c.rolling(200).mean()
    delta=c.diff(); up=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    dn=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    rsi=100-100/(1+up/dn.replace(0,np.nan))
    rsi=rsi.mask((dn==0) & (up>0),100).mask((dn==0) & (up==0),50)
    x["RSI"]=rsi.fillna(50)
    e12=c.ewm(span=12,adjust=False).mean(); e26=c.ewm(span=26,adjust=False).mean()
    x["MACD"]=e12-e26; x["MACD_SIGNAL"]=x.MACD.ewm(span=9,adjust=False).mean()
    prev=c.shift(); tr=pd.concat([x.High-x.Low,(x.High-prev).abs(),(x.Low-prev).abs()],axis=1).max(axis=1)
    x["ATR"]=tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    x["RET"]=c.pct_change()
    return x

def wprob(p,g):
    p=np.clip(np.asarray(p,float),0,1); a=p**g; b=(1-p)**g
    return np.divide(a,(a+b)**(1/g),out=np.zeros_like(a),where=(a+b)!=0)

def cpt_value(r,alpha=.88,beta=.88,lam=2.25,gp=.61,gm=.69):
    r=np.asarray(r,float); r=r[np.isfinite(r)]
    if len(r)<20:return 0.
    total=0.
    for arr,g,power,sign in [(np.sort(r[r>=0])[::-1],gp,alpha,1),
                             (np.sort(np.abs(r[r<0]))[::-1],gm,beta,-lam)]:
        if len(arr):
            # Descending magnitudes: accumulate tail probabilities from zero.
            # Each domain uses the full sample size, not a conditional probability.
            p=np.arange(1,len(arr)+1)/len(r)
            weights=wprob(p,g)-wprob(np.r_[0,p[:-1]],g)
            total+=sign*np.sum(weights*arr**power)
    return float(total)

def cpt_series(x,window=126):
    a=x.RET.fillna(0).to_numpy(); v=np.zeros(len(a))
    for i in range(window,len(a)): v[i]=cpt_value(a[i-window:i])
    s=pd.Series(v,index=x.index); scale=s.rolling(126,min_periods=30).std()
    return (s/scale.replace(0,np.nan)).clip(-1,1).fillna(0)

def tech_score(r):
    s=0.
    if pd.notna(r.SMA50) and pd.notna(r.SMA200): s += .25 if r.SMA50>r.SMA200 else -.25
    if pd.notna(r.SMA50): s += .20 if r.Close>r.SMA50 else -.20
    s += .15 if r.MACD>r.MACD_SIGNAL else -.15
    s += .10 if r.RSI<30 else (-.15 if r.RSI>70 else (.05 if r.RSI>=50 else -.05))
    return float(np.clip(s,-1,1))

def fundamentals(ticker):
    """Latest snapshot only; deliberately excluded from historical backtest."""
    t=yf.Ticker(ticker); info={}; notes=[]
    try: info=t.get_info() or {}
    except Exception: notes.append("Allgemeiner Fundamental-Snapshot nicht verfügbar.")
    facts={"forward_pe":info.get("forwardPE"),"trailing_pe":info.get("trailingPE"),
           "market_cap":info.get("marketCap"),"analyst_target":info.get("targetMeanPrice"),
           "currency":info.get("currency"),"financial_currency":info.get("financialCurrency")}
    score=0.
    try:
        q=t.quarterly_income_stmt
        if isinstance(q.columns,pd.DatetimeIndex): q=q.sort_index(axis=1,ascending=False)
        def row_contains(key):
            return next((i for i in q.index if key in str(i).lower()),None)
        for key,label,weight in [("total revenue","Umsatz",.35),("net income","Nettoergebnis",.25)]:
            k=row_contains(key)
            if k is not None:
                z=pd.to_numeric(q.loc[k],errors="coerce").replace([np.inf,-np.inf],np.nan)
                previous=4
                if isinstance(z.index,pd.DatetimeIndex) and len(z):
                    distance=abs(z.index-(z.index[0]-pd.DateOffset(years=1)))
                    previous=int(distance.argmin()) if distance.min()<=pd.Timedelta(days=15) else len(z)
                if len(z)>previous and pd.notna(z.iloc[0]) and pd.notna(z.iloc[previous]):
                    current,base=float(z.iloc[0]),float(z.iloc[previous])
                    if base!=0:
                        change=(current-base)/abs(base)
                        label_change="YoY" if base>0 else "Veränderung / |Vorjahreswert|"
                        notes.append(f"{label} {label_change}: {change:.1%}")
                        score += weight*(1 if change>.08 else (.3 if change>0 else (-.6 if change<0 else 0)))
                    else:
                        notes.append(f"{label}: Vorjahreswert 0; aktueller Wert {current:,.0f} (keine Prozentangabe).")
                        score += weight*(1 if current>0 else (-.6 if current<0 else 0))
                else:
                    notes.append(f"{label}: vergleichbare Vorjahresquartalsdaten fehlen.")
    except Exception: notes.append("Quartals-Ergebnisdaten nicht auswertbar.")
    try:
        cf=t.quarterly_cashflow
        if isinstance(cf.columns,pd.DatetimeIndex): cf=cf.sort_index(axis=1,ascending=False)
        oc=next((i for i in cf.index if "operating cash flow" in str(i).lower()),None)
        cap=next((i for i in cf.index if "capital expenditure" in str(i).lower()),None)
        if oc is not None and cap is not None and len(cf.columns):
            # Read both components from the same quarter; missing CapEx is not zero.
            op=pd.to_numeric(cf.loc[oc],errors="coerce").iloc[0]
            cp=pd.to_numeric(cf.loc[cap],errors="coerce").iloc[0]
            if np.isfinite(op) and np.isfinite(cp):
                fcf=float(op-abs(cp))
                facts["latest_quarter_fcf"]=fcf; score += .2 if fcf>0 else (-.2 if fcf<0 else 0)
                notes.append(f"Free Cash Flow letztes Quartal: {fcf:,.0f} {info.get('financialCurrency') or 'Berichtswährung unbekannt'}")
            else: notes.append("Free Cash Flow: aktuelle Quartalsdaten unvollständig.")
        else: notes.append("Free Cash Flow: Operating Cash Flow oder CapEx fehlt.")
    except Exception: notes.append("Quartals-Cashflowdaten nicht auswertbar.")
    pe=facts["forward_pe"]
    try:
        pe=float(pe)
        if not np.isfinite(pe): pe=None
    except (TypeError,ValueError): pe=None
    if pe and pe>0: score += .1 if pe<30 else (-.1 if pe>60 else 0)
    if pe: notes.append(f"Forward-KGV: {pe:.1f}")
    return facts,float(np.clip(score,-1,1)),notes

def backtest(x,use_cpt,dd_limit=.25,cost_bps=10):
    """Close signals execute at the next Open; gaps belong to the old position.

    The drawdown limit is checked at each Close. A breach permanently disables
    new entries and liquidates at the next available Open, including gap risk
    and transaction costs. A final-day breach leaves the position marked to Close.
    """
    if len(x)<2: raise ValueError("Backtest benötigt mindestens zwei Handelstage.")
    if not isinstance(x.index,pd.DatetimeIndex) or not x.index.is_monotonic_increasing or not x.index.is_unique or x.index.hasnans:
        raise ValueError("Backtest benötigt eindeutige, aufsteigend sortierte Handelstage.")
    if not np.isfinite(dd_limit) or not 0<dd_limit<1:
        raise ValueError("Drawdown-Limit muss zwischen 0 und 1 liegen.")
    if not np.isfinite(cost_bps) or not 0<=cost_bps<10000:
        raise ValueError("Transaktionskosten müssen zwischen 0 und 10000 Basispunkten liegen.")
    if not np.isfinite(x[["Open","Close"]].to_numpy(dtype=float)).all() or (x[["Open","Close"]]<=0).any().any():
        raise ValueError("Backtest benötigt endliche, positive Eröffnungs-/Schlusskurse.")
    t=x.copy(); t["TECH"]=t.apply(tech_score,axis=1)
    t["CPT"]=cpt_series(t) if use_cpt else 0.
    score=.65*t.TECH+.35*t.CPT if use_cpt else t.TECH
    target=pd.Series(np.nan,index=t.index); target[score>.10]=1.; target[score<-.20]=0.
    desired=target.ffill().fillna(0).shift(1).fillna(0).to_numpy()
    opens=t.Open.to_numpy(dtype=float); closes=t.Close.to_numpy(dtype=float)
    positions=np.zeros(len(t)); returns=np.zeros(len(t)); equities=np.ones(len(t)); drawdowns=np.zeros(len(t))
    stopped=False; previous_position=0.; equity=1.; peak=1.
    for i in range(len(t)):
        position=0. if stopped else desired[i]
        gap=opens[i]/closes[i-1]-1 if i else 0.
        turnover=abs(position-previous_position)
        factor=(1+previous_position*gap)*(1-turnover*cost_bps/10000)*(1+position*(closes[i]/opens[i]-1))
        equity*=factor; peak=max(peak,equity)
        positions[i]=position; returns[i]=factor-1; equities[i]=equity; drawdowns[i]=equity/peak-1
        if drawdowns[i]<=-dd_limit: stopped=True
        previous_position=position
    pos=pd.Series(positions,index=t.index); sr=pd.Series(returns,index=t.index)
    eq=pd.Series(equities,index=t.index); dd=pd.Series(drawdowns,index=t.index)
    years=max((t.index[-1]-t.index[0]).days/365.25,1/252)
    m={"Total Return":eq.iloc[-1]-1,"CAGR":eq.iloc[-1]**(1/years)-1,
       "Annual Volatility":sr.std()*np.sqrt(252),
       "Sharpe rf=0":sr.mean()/sr.std()*np.sqrt(252) if sr.std()>0 else 0,
       "Max Drawdown":dd.min(),"Exposure":pos.mean()}
    return pd.DataFrame({"Close":t.Close,"Score":score,"Position":pos,"Return":sr,"Equity":eq,"Drawdown":dd}),m

def monte_carlo(x,cfg):
    for name in ("mc_paths","mc_days"):
        value=getattr(cfg,name)
        if isinstance(value,bool) or not isinstance(value,(int,np.integer)) or value<1:
            raise ValueError(f"{name} muss eine positive ganze Zahl sein.")
    if len(x)<3 or not np.isfinite(x.Close.to_numpy(dtype=float)).all() or (x.Close<=0).any():
        raise ValueError("Monte-Carlo benötigt mindestens drei endliche, positive Schlusskurse.")
    r=x.Close.pct_change(fill_method=None).dropna(); mu=float(r.mean()); sd=float(r.std())
    if not np.isfinite([mu,sd]).all(): raise ValueError("Monte-Carlo-Renditen sind nicht auswertbar.")
    rng=np.random.default_rng(cfg.seed)
    # Simple returns cannot fall below -100%; an extreme normal draw is capped there.
    sim=np.maximum(rng.normal(mu,sd,(cfg.mc_paths,cfg.mc_days)),-1.)
    paths=np.cumprod(1+sim,axis=1); terminal=paths[:,-1]-1
    peak=np.maximum.accumulate(np.column_stack([np.ones(cfg.mc_paths),paths]),axis=1)[:,1:]
    m={"median_return":np.median(terminal),"p05_return":np.quantile(terminal,.05),
       "p95_return":np.quantile(terminal,.95),"prob_loss":np.mean(terminal<0),
       "median_max_drawdown":np.median((paths/peak-1).min(axis=1)),
       "p05_max_drawdown":np.quantile((paths/peak-1).min(axis=1),.05)}
    return m,terminal

def email_report(subject,body):
    keys=["BT_SMTP_HOST","BT_SMTP_USER","BT_SMTP_PASSWORD","BT_EMAIL_TO"]
    if not all(os.getenv(k) for k in keys): return False
    msg=EmailMessage(); sender=os.getenv("BT_EMAIL_FROM",os.environ["BT_SMTP_USER"])
    msg["Subject"]=subject; msg["From"]=sender; msg["To"]=os.environ["BT_EMAIL_TO"]; msg.set_content(body)
    with smtplib.SMTP(os.environ["BT_SMTP_HOST"],int(os.getenv("BT_SMTP_PORT","587")),timeout=20) as s:
        s.starttls(); s.login(os.environ["BT_SMTP_USER"],os.environ["BT_SMTP_PASSWORD"]); s.send_message(msg)
    return True

def main(cfg):
    x=indicators(prices(cfg)).dropna(subset=["ATR","SMA50"])
    if len(x)<3:
        raise RuntimeError("Mindestens 52 gültige Handelstage für Indikatoren und Simulation erforderlich.")
    if len(x)<220: print("WARNUNG: Weniger als 220 Handelstage; SMA200/Backtest eingeschränkt.")
    facts,fs,fn=fundamentals(cfg.ticker) if cfg.include_fundamentals else ({},0.,["Fundamental-Snapshot deaktiviert."])
    x["CPT"]=cpt_series(x); x["TECH"]=x.apply(tech_score,axis=1)
    x["HYBRID"]=.5*x.TECH+.3*x.CPT+.2*fs
    last=x.iloc[-1]; recent_high=x.High.tail(20).max(); stop=recent_high-cfg.atr_stop_multiple*last.ATR
    if last.Close<stop: signal="EXIT REVIEW – ATR-Risikogrenze unterschritten"
    elif last.HYBRID<=-.45: signal="EXIT REVIEW – negativer Hybridscore"
    elif last.HYBRID<=-.15: signal="REDUCE REVIEW – Trend/Risiko schwächer"
    else: signal="HOLD / WEITER BEOBACHTEN"
    tech,tm=backtest(x,False,cfg.max_drawdown_limit,cfg.transaction_cost_bps)
    hybrid,hm=backtest(x,True,cfg.max_drawdown_limit,cfg.transaction_cost_bps)
    mc,terminal=monte_carlo(x,cfg)
    price=float(last.Close); currency=cfg.currency or facts.get("currency") or "Kurswährung unbekannt"
    report=[f"Behavioral Trading v{__version__} – {cfg.ticker} – {x.index[-1].date()}",f"Signal: {signal}",f"Kurs: {price:.2f} {currency}"]
    if cfg.entry_price is not None:
        report.extend([f"Referenz-Einstieg: {cfg.entry_price:.2f} {currency}",f"Rendite ggü. Einstieg: {price/cfg.entry_price-1:.2%}"])
        if cfg.shares is not None:
            report.append(f"Gewinn/Verlust bei {cfg.shares:g} Stück: {(price-cfg.entry_price)*cfg.shares:,.2f} {currency} (ohne Kosten/Steuern)")
    else: report.append("Kein Referenz-Einstieg angegeben; persönliche Gewinn-/Verlustrechnung entfällt.")
    report += [
            f"Hybridscore: {last.HYBRID:+.3f} | Technik: {last.TECH:+.3f} | CPT: {last.CPT:+.3f} | Fundamental: {fs:+.3f}",
            f"RSI: {last.RSI:.1f} | ATR: {last.ATR:.2f} {currency} | ATR-Schwelle: {stop:.2f} {currency}","Fundamental-Snapshot:"]+fn+[
            "Backtest (Long/Flat; Schlusskurssignal, Ausführung zur nächsten Eröffnung):",
            "Drawdown-Grenze: Ausstieg zur nächsten Eröffnung; auslösender Verlust, Kurslücken und Kosten bleiben enthalten. Danach keine Neueinstiege.",
            "ATR-Schwelle und aktueller Hybridscore sind nicht Bestandteil dieser historischen Strategieregeln.",
            f"Technik CAGR {tm['CAGR']:.2%}, MaxDD {tm['Max Drawdown']:.2%}, Sharpe {tm['Sharpe rf=0']:.2f}",
            f"Technik+CPT CAGR {hm['CAGR']:.2%}, MaxDD {hm['Max Drawdown']:.2%}, Sharpe {hm['Sharpe rf=0']:.2f}",
            f"Monte-Carlo ({cfg.mc_days} Handelstage, Normalverteilung, Untergrenze -100% je Tag):",
            f"Medianrendite {mc['median_return']:.2%}; 5%-Quantil {mc['p05_return']:.2%}; 95%-Quantil {mc['p95_return']:.2%}",
            f"Wahrscheinlichkeit negativer Endrendite {mc['prob_loss']:.2%}",
            f"Median MaxDD {mc['median_max_drawdown']:.2%}; schlechtes 5%-Quantil MaxDD {mc['p05_max_drawdown']:.2%}",
            "Einschränkungen: Fundamentaldaten sind nur aktueller Snapshot und nicht im historischen Backtest verwendet.",
            "Monte-Carlo-Normalverteilung kann Sprünge, Regimewechsel und Extremrisiken unterschätzen.",
            "CPT-Skalierung ist experimentell und kann über längere Zeit bei -1/+1 liegen; Modellüberarbeitung ausstehend.",
            "Signal ist eine Prüf-/Beobachtungshilfe, keine Orderanweisung."]
    body="\n".join(report); print("\n"+body)
    slug=ticker_slug(cfg.ticker)
    out=Path(cfg.output_dir) if cfg.output_dir else Path("output")/slug
    out.mkdir(exist_ok=True,parents=True)
    def output(name): return out/f"{slug}_{name}"
    x.to_csv(output("market_analysis.csv"))
    tech.to_csv(output("technical_backtest.csv")); hybrid.to_csv(output("hybrid_backtest.csv"))
    pd.DataFrame([tm,hm],index=["Technical","Technical+CPT"]).to_csv(output("backtest_comparison.csv"))
    pd.DataFrame([facts]).to_csv(output("fundamentals_snapshot.csv"),index=False)
    pd.DataFrame({"simulated_terminal_return":terminal}).to_csv(output("monte_carlo.csv"),index=False)
    output("signal_report.txt").write_text(body,encoding="utf-8")
    metadata={"version":__version__,"ticker":cfg.ticker,"currency":currency,"last_session":str(x.index[-1].date()),"config":asdict(cfg)}
    output("run_metadata.json").write_text(json.dumps(metadata,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    fig,ax=plt.subplots(figsize=(12,5)); ax.plot(x.index,x.Close,label=cfg.ticker); ax.plot(x.index,x.SMA50,label="SMA50"); ax.plot(x.index,x.SMA200,label="SMA200"); ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(output("price_trend.png"),dpi=150); plt.close(fig)
    fig,ax=plt.subplots(figsize=(12,5)); ax.plot(tech.index,tech.Equity,label="Technik"); ax.plot(hybrid.index,hybrid.Equity,label="Technik+CPT"); ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(output("equity_curve.png"),dpi=150); plt.close(fig)
    fig,ax=plt.subplots(figsize=(10,5)); ax.hist(terminal,bins=50); ax.set_title(f"Monte-Carlo: Endrenditen nach {cfg.mc_days} Handelstagen"); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(output("monte_carlo.png"),dpi=150); plt.close(fig)
    if cfg.send_email:
        try: print("E-Mail:", "versendet" if email_report(f"Behavioral Trading v{__version__} – {cfg.ticker} – {signal}",body) else "nicht konfiguriert")
        except Exception as e: print("E-Mail-Fehler:",e)
    else: print("E-Mail: deaktiviert (--email zum Aktivieren)")
    print("Dateien gespeichert in:",out.resolve())


def cli(argv=None):
    cfg=parse_config(argv)
    try:
        main(cfg)
    except (ValueError,RuntimeError,OSError) as error:
        print(f"Fehler: {error}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__": raise SystemExit(cli())
