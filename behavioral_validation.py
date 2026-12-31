"""Chronological checks of fixed rules, plus locally recorded prospective protocols.

No fitting, parameter search, significance claim or data-provider access occurs here.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

STRATEGIES=("Technical","Technical+CPT","Buy and Hold")
OHLCV=["Open","High","Low","Close","Volume"]


def _integer(value,name,minimum=20):
    if isinstance(value,bool) or not isinstance(value,int) or value<minimum:
        raise ValueError(f"{name} muss eine ganze Zahl ab {minimum} sein.")


def _index(index):
    if not isinstance(index,pd.DatetimeIndex) or index.hasnans or not index.is_unique or not index.is_monotonic_increasing:
        raise ValueError("Prüfung benötigt eindeutige, aufsteigend sortierte Handelstage.")


def chronological_splits(index,holdout=252,fold=126,min_history=252):
    """Return inclusive anchor/end offsets; only return intervals are disjoint."""
    _index(index)
    for value,name in [(holdout,"Holdout"),(fold,"Prüffenster"),(min_history,"Mindesthistorie")]:
        _integer(value,name)
    sessions=len(index)-1
    development_end=sessions-holdout
    folds=(development_end-min_history)//fold
    if folds<2:
        needed=min_history+2*fold+holdout
        raise ValueError(f"Zeitprüfung benötigt mindestens {needed} auswertbare Sitzungen nach der Indikator-Anlaufphase; vorhanden: {max(sessions,0)}. Längere Historie wählen oder Fenster vor der Prüfung festlegen.")
    first_anchor=development_end-folds*fold
    result=[{"phase":"walk_forward","fold":i+1,"anchor":first_anchor+i*fold,
             "end":first_anchor+(i+1)*fold} for i in range(folds)]
    result.append({"phase":"holdout","fold":0,"anchor":development_end,"end":sessions})
    return result


def _run_segment(frame,cfg,backtest,buy_and_hold):
    # Snapshot columns are intentionally not passed to any historical strategy.
    frame=frame.drop(columns=["SNAPSHOT_HYBRID","HYBRID"],errors="ignore").copy()
    return {
        "Technical":backtest(frame.copy(),False,cfg.max_drawdown_limit,cfg.transaction_cost_bps),
        "Technical+CPT":backtest(frame.copy(),True,cfg.max_drawdown_limit,cfg.transaction_cost_bps),
        "Buy and Hold":buy_and_hold(frame.copy(),cfg.transaction_cost_bps),
    }


def temporal_validation(evaluation,cfg,backtest,buy_and_hold,version):
    splits=chronological_splits(evaluation.index,cfg.holdout_sessions,cfg.fold_sessions,cfg.min_history_sessions)
    rows=[]; curves=[]
    for split in splits:
        frame=evaluation.iloc[split["anchor"]:split["end"]+1].copy()
        for strategy,(curve,metrics) in _run_segment(frame,cfg,backtest,buy_and_hold).items():
            rows.append({"Phase":split["phase"],"Fold":split["fold"],"Strategy":strategy,
                         "History Start":evaluation.index[0].date().isoformat(),
                         "History End":frame.index[0].date().isoformat(),
                         "First Evaluation Session":frame.index[1].date().isoformat(),**metrics})
            item=curve.copy(); item.insert(0,"Strategy",strategy)
            item.insert(0,"Fold",split["fold"]); item.insert(0,"Phase",split["phase"])
            item.index.name="Date"; curves.append(item)
    periods=pd.DataFrame(rows)
    paired=periods.set_index(["Phase","Fold","Strategy"])["Total Return"]
    periods["Excess Return vs Buy and Hold"]=[
        row["Total Return"]-paired.loc[(row["Phase"],row["Fold"],"Buy and Hold")] for row in rows]
    summary={}
    walk=periods[periods.Phase=="walk_forward"]
    for strategy in STRATEGIES:
        values=walk.loc[walk.Strategy==strategy,"Excess Return vs Buy and Hold"]
        summary[strategy]={"folds":len(values),"positive_excess_folds":int((values>0).sum()),
                           "median_excess_return":float(values.median())}
    holdout=periods[periods.Phase=="holdout"]
    metadata={"version":version,"assessment":"retrospective_chronological_check",
              "independent_unseen_data_verified":False,"parameter_fitting":False,
              "settings":_settings(cfg),"source_sha256":_source_hashes(),
              "evaluation_history_sha256":hashlib.sha256(_history(evaluation).to_csv(date_format="%Y-%m-%d",float_format="%.17g").encode()).hexdigest(),
              "holdout_sessions":cfg.holdout_sessions,"fold_sessions":cfg.fold_sessions,
              "min_history_sessions":cfg.min_history_sessions,"fold_count":len(splits)-1,
              "restart_each_period":True,"walk_forward_summary":summary,
              "holdout":holdout.to_dict(orient="records"),
              "limitation":"Bereits betrachtete Historie ist kein neuer unabhängiger Prognosenachweis. Keine Verkettung oder Gesamt-CAGR aus zurückgesetzten Fenstern."}
    report=["Chronologische Rückprüfung unveränderter Regeln:",
            "Retrospektive Analyse; nicht als unabhängige Out-of-Sample-Bestätigung zu verstehen.",
            f"{len(splits)-1} aufeinanderfolgende Fenster mit je {cfg.fold_sessions} Sitzungen; abschließender Holdout mit {cfg.holdout_sessions} Sitzungen.",
            "Keine Parametersuche und kein Modelltraining. Historie dient ausschließlich der kausalen Indikatorberechnung.",
            "Jedes Fenster startet mit eigenem Kapital und neuer Drawdown-Grenze; Fenster werden nicht zu einer handelbaren Gesamtrendite verkettet."]
    for strategy in STRATEGIES:
        item=summary[strategy]
        report.append(f"{strategy}: besser als Kaufen und Halten in {item['positive_excess_folds']}/{item['folds']} Fenstern; mediane Renditedifferenz {item['median_excess_return']:+.2%}.")
    report.append("Letzter abgegrenzter Zeitraum:")
    for row in holdout.to_dict(orient="records"):
        report.append(f"{row['Strategy']}: {row['First Evaluation Session']} bis {row['Backtest End']}; Rendite {row['Total Return']:.2%}; Differenz zu Kaufen und Halten {row['Excess Return vs Buy and Hold']:+.2%}; MaxDD {row['Max Drawdown']:.2%}.")
    report.append("Ein positiver Vergleich ist deskriptiv und kein Signifikanz- oder Zukunftsnachweis.")
    return {"periods":periods,"curves":pd.concat(curves),"metadata":metadata,"report":report}


def _json_write(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")


def save_temporal_result(result,prefix):
    prefix=Path(prefix); prefix.parent.mkdir(parents=True,exist_ok=True)
    result["periods"].to_csv(str(prefix)+"_validation_periods.csv",index=False)
    result["curves"].to_csv(str(prefix)+"_validation_curves.csv")
    _json_write(Path(str(prefix)+"_validation_metadata.json"),result["metadata"])
    Path(str(prefix)+"_validation_report.txt").write_text("\n".join(result["report"])+"\n",encoding="utf-8")


def _history(data):
    _index(data.index)
    if data.empty: raise ValueError("Kurshistorie darf nicht leer sein.")
    if not set(OHLCV).issubset(data.columns): raise ValueError("OHLCV-Historie unvollständig.")
    result=data[OHLCV].astype(float).copy()
    result.index=pd.to_datetime(result.index.strftime("%Y-%m-%d")); _index(result.index)
    if not np.isfinite(result.to_numpy()).all() or (result[OHLCV[:4]]<=0).any().any() or (result.Volume<0).any():
        raise ValueError("Ungültige Werte in der Protokoll-Historie.")
    return result


def _source_hashes():
    root=Path(__file__).resolve().parent
    return {name:hashlib.sha256((root/name).read_bytes()).hexdigest()
            for name in ("behavioral_trading.py","behavioral_validation.py")}


def _digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def _settings(cfg):
    return {"ticker":cfg.ticker,"max_drawdown_limit":cfg.max_drawdown_limit,
            "transaction_cost_bps":cfg.transaction_cost_bps}


def freeze_protocol(data,cfg,path,version,now=None):
    """Record future-only rules and raw context; never overwrite a prior protocol."""
    data=_history(data)
    _integer(cfg.holdout_sessions,"Prüfzeitraum")
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None: raise ValueError("Protokoll-Zeitstempel benötigt eine Zeitzone.")
    today=now.astimezone(timezone.utc).date()
    if data.index[-1].date()>today: raise ValueError("Historie enthält Kurstage nach dem Erstellungsdatum.")
    # Today's daily candle may still change; it is context later, never frozen now.
    data=data.loc[data.index<pd.Timestamp(today)].copy()
    if len(data)<201: raise ValueError("Protokoll benötigt mindestens 201 gültige Kurstage vor dem UTC-Erstellungstag.")
    path=Path(path); history_path=path.with_name(path.stem+".history.csv")
    if path.exists() or history_path.exists(): raise ValueError("Vorhandenes Prüfprotokoll oder seine Historie wird nicht überschrieben; neues Ausgabeverzeichnis wählen.")
    csv=data.to_csv(index_label="Date",date_format="%Y-%m-%d",float_format="%.17g").encode()
    plan={"schema_version":1,"version":version,"created_utc":now.astimezone(timezone.utc).isoformat(),
          "evaluate_after_date":today.isoformat(),"frozen_last_session":data.index[-1].date().isoformat(),
          "evaluation_sessions":cfg.holdout_sessions,"settings":_settings(cfg),"source_sha256":_source_hashes(),
          "history_file":history_path.name,"history_sha256":hashlib.sha256(csv).hexdigest(),
          "primary_comparison":"Technical+CPT total return minus Buy and Hold total return, net of configured costs",
          "restart_at_test_start":True,"parameter_fitting":False,
          "independent_registration_verified":False,
          "limitation":"Lokales Protokoll mit Integritätsprüfungen, keine unabhängig bestätigte Vorregistrierung oder vertrauenswürdige Zeitstempelstelle."}
    plan["protocol_sha256"]=_digest(plan)
    path.parent.mkdir(parents=True,exist_ok=True)
    created_history=False
    try:
        with history_path.open("xb") as stream: stream.write(csv)
        created_history=True
        with path.open("x",encoding="utf-8") as stream:
            json.dump(plan,stream,indent=2,ensure_ascii=False,allow_nan=False); stream.write("\n")
    except Exception:
        if created_history: history_path.unlink()
        raise
    return path


def evaluate_protocol(path,incoming,cfg,version,prepare_analysis,backtest,buy_and_hold):
    """Use exactly the frozen number of sessions after the creation calendar date.

    Future scores are withheld until the whole horizon is present. Frozen price
    overlap must remain unchanged; revised adjusted prices require a new protocol.
    """
    path=Path(path); plan=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(plan,dict): raise ValueError("Ungültiges Prüfprotokoll.")
    checksum=plan.get("protocol_sha256")
    contents={key:value for key,value in plan.items() if key!="protocol_sha256"}
    if checksum!=_digest(contents): raise ValueError("Prüfprotokoll wurde verändert oder ist beschädigt.")
    required={"schema_version","version","settings","source_sha256","history_file","history_sha256","evaluation_sessions","evaluate_after_date","created_utc","frozen_last_session"}
    if not required.issubset(plan) or plan["schema_version"]!=1:
        raise ValueError("Prüfprotokoll-Schema wird nicht unterstützt.")
    if plan["version"]!=version or plan["source_sha256"]!=_source_hashes() or plan["settings"]!=_settings(cfg):
        raise ValueError("Modellversion, Programmcode oder Strategieregeln weichen vom eingefrorenen Protokoll ab.")
    _integer(plan["evaluation_sessions"],"Protokoll-Prüfzeitraum")
    name=plan["history_file"]
    if not isinstance(name,str) or Path(name).name!=name or name in (".",".."):
        raise ValueError("Ungültiger Historienpfad im Prüfprotokoll.")
    history_path=path.parent/name
    if hashlib.sha256(history_path.read_bytes()).hexdigest()!=plan["history_sha256"]:
        raise ValueError("Gespeicherte Kurshistorie wurde verändert oder ist beschädigt.")
    frozen=_history(pd.read_csv(history_path,index_col=0,parse_dates=True,float_precision="round_trip"))
    incoming=_history(incoming)
    if frozen.index[-1].date().isoformat()!=plan["frozen_last_session"]:
        raise ValueError("Stichtag und gespeicherte Historie stimmen nicht überein.")
    if frozen.index[-1] not in incoming.index:
        raise ValueError("Neue Kursabfrage muss bis zum eingefrorenen Stichtag zurückreichen; längere Historie wählen.")
    common=frozen.index.intersection(incoming.index)
    if not np.isclose(frozen.loc[common].to_numpy(),incoming.loc[common].to_numpy(),rtol=1e-10,atol=1e-12).all():
        raise ValueError("Historische Kurse wurden revidiert; ursprüngliches Protokoll wird nicht mit geänderten Kursen fortgesetzt.")
    joined=pd.concat([frozen,incoming.loc[incoming.index>frozen.index[-1]]])
    cutoff=pd.Timestamp(plan["evaluate_after_date"])
    created=datetime.fromisoformat(plan["created_utc"])
    if created.tzinfo is None or cutoff.date()!=created.astimezone(timezone.utc).date() or frozen.index[-1]>cutoff:
        raise ValueError("Ungültiger zeitlicher Stichtag im Prüfprotokoll.")
    future=joined.index[joined.index>cutoff]
    count=len(future); required_count=plan["evaluation_sessions"]
    metadata={"version":version,"assessment":"prospective_fixed_protocol","protocol_sha256":checksum,
              "data_asof":joined.index[-1].date().isoformat(),"evaluation_after_date":str(cutoff.date()),
              "required_sessions":required_count,"observed_sessions":count,
              "independent_registration_verified":False,"parameter_fitting":False,
              "status":"pending" if count<required_count else "complete"}
    if count<required_count:
        report=[f"Prospektives Prüfprotokoll: noch nicht vollständig ({count}/{required_count} neue Sitzungen).",
                "Keine Zwischen-Performance ausgewertet; Zeitraum und Regeln bleiben unverändert."]
        return {"metadata":metadata,"report":report,"curves":None}
    end=future[required_count-1]
    # Even indicator preparation never receives observations beyond the fixed end.
    _,ready=prepare_analysis(joined.loc[:end].copy())
    before=ready.index[ready.index<=cutoff]
    if not len(before): raise ValueError("Vollständige Indikator-Anlaufphase vor Prüfungsbeginn fehlt.")
    frame=ready.loc[before[-1]:end].copy()
    if len(frame)!=required_count+1: raise ValueError("Prüfzeitraum enthält unvollständige Indikatorsitzungen.")
    comparisons=_run_segment(frame,cfg,backtest,buy_and_hold)
    metrics={name:value[1] for name,value in comparisons.items()}
    excess=float(metrics["Technical+CPT"]["Total Return"]-metrics["Buy and Hold"]["Total Return"])
    metadata.update({"evaluation_start":frame.index[1].date().isoformat(),"evaluation_end":end.date().isoformat(),
                     "backtests":metrics,"primary_excess_return":excess,
                     "limitation":"Festes lokales Protokoll; keine unabhängig bestätigte Vorregistrierung und kein statistischer Signifikanznachweis."})
    curves=[]
    for name,(curve,_) in comparisons.items():
        curve=curve.copy(); curve.insert(0,"Strategy",name); curve.index.name="Date"; curves.append(curve)
    report=[f"Prospektiver Protokollzeitraum abgeschlossen: {metadata['evaluation_start']} bis {metadata['evaluation_end']} ({required_count} Sitzungen)."]
    for name,item in metrics.items():
        report.append(f"{name}: Rendite {item['Total Return']:.2%}; MaxDD {item['Max Drawdown']:.2%}; Investitionsquote {item['Exposure']:.1%}.")
    report += [f"Vorab festgelegter Vergleich Technik+CPT minus Kaufen und Halten: {excess:+.2%}.",metadata["limitation"]]
    return {"metadata":metadata,"report":report,"curves":pd.concat(curves)}


def save_protocol_result(result,prefix):
    prefix=Path(prefix); prefix.parent.mkdir(parents=True,exist_ok=True)
    status=result["metadata"]["status"]
    stem=str(prefix)+"_prospective_"+result["metadata"]["protocol_sha256"][:12]+"_"+status
    _json_write(Path(stem+"_metadata.json"),result["metadata"])
    Path(stem+"_report.txt").write_text("\n".join(result["report"])+"\n",encoding="utf-8")
    if result["curves"] is not None: result["curves"].to_csv(stem+"_curves.csv")
