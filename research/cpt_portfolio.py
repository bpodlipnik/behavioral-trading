"""Finite-grid CPT portfolio research; not a calibrated Hens-paper replication."""
from dataclasses import dataclass, fields, asdict
from datetime import datetime, timezone
from pathlib import Path
import argparse
import csv
import hashlib
import json
import math
import re
import sys

import numpy as np
import pandas as pd

__version__ = "0.1.0"
POLICIES = ("CPT candidate set", "CPT on MV frontier", "Constrained equal allocation", "Cash")


@dataclass(frozen=True)
class Profile:
    profile_id: str
    profile_type: str
    base_currency: str
    horizon_sessions: int
    sessions_per_year: int
    lookback_sessions: int
    min_evaluation_periods: int
    reference_annual_return: float
    cash_annual_return: float
    gain_curvature: float
    loss_curvature: float
    loss_aversion: float
    probability_weighting_gains: float
    probability_weighting_losses: float
    weight_step: float
    max_asset_weight: float
    min_cash_weight: float
    transaction_cost_bps: float

    def __post_init__(self):
        if not isinstance(self.profile_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", self.profile_id):
            raise ValueError("Ungültige Profilkennung.")
        if self.profile_type not in ("illustrative", "user_supplied_uncalibrated"):
            raise ValueError("Profil muss als beispielhaft oder ungeprüfte Nutzereingabe gekennzeichnet sein.")
        if not isinstance(self.base_currency, str) or not re.fullmatch(r"[A-Z]{3}", self.base_currency):
            raise ValueError("Basiswährung als dreistelligen Großbuchstabencode angeben.")
        for name, minimum in (("horizon_sessions", 5), ("sessions_per_year", 1),
                              ("lookback_sessions", 50), ("min_evaluation_periods", 2)):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                raise ValueError(f"{name} muss eine ganze Zahl ab {minimum} sein.")
        if self.lookback_sessions % self.horizon_sessions or self.lookback_sessions // self.horizon_sessions < 10:
            raise ValueError("Historie muss mindestens zehn vollständige, nicht überlappende Horizontblöcke enthalten.")
        for field in fields(self):
            if field.name in {"profile_id", "profile_type", "base_currency", "horizon_sessions", "sessions_per_year", "lookback_sessions", "min_evaluation_periods"}:
                continue
            value = getattr(self, field.name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{field.name} muss eine endliche Zahl sein.")
        if min(self.reference_annual_return, self.cash_annual_return) <= -1:
            raise ValueError("Jährliche Referenz-/Cashrenditen müssen größer als -100% sein.")
        if min(self.gain_curvature, self.loss_curvature, self.loss_aversion) <= 0:
            raise ValueError("Krümmungen und Verlustaversion müssen positiv sein.")
        if not all(.3 <= value <= 1 for value in (self.probability_weighting_gains, self.probability_weighting_losses)):
            raise ValueError("Diese Forschungsvariante unterstützt Wahrscheinlichkeitsparameter von 0.3 bis 1.")
        if not 0 < self.weight_step <= 1 or not np.isclose(1 / self.weight_step, round(1 / self.weight_step)):
            raise ValueError("Gewichtsschritt muss 1/n sein, z. B. 0.1 oder 0.05.")
        if not 0 < self.max_asset_weight <= 1 or not 0 <= self.min_cash_weight <= 1:
            raise ValueError("Ungültige Gewichtsgrenzen.")
        if not 0 <= self.transaction_cost_bps < 10000:
            raise ValueError("Kosten müssen zwischen 0 und 10000 Basispunkten liegen.")

    @property
    def reference_return(self):
        return (1 + self.reference_annual_return) ** (self.horizon_sessions / self.sessions_per_year) - 1

    @property
    def cash_horizon_return(self):
        return (1 + self.cash_annual_return) ** (self.horizon_sessions / self.sessions_per_year) - 1

    @property
    def cash_daily_return(self):
        return (1 + self.cash_annual_return) ** (1 / self.sessions_per_year) - 1


def load_profile(path):
    values = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(values, dict):
        raise ValueError("Profil muss ein JSON-Objekt sein.")
    expected = {field.name for field in fields(Profile)}
    if set(values) != expected:
        raise ValueError(f"Profilfelder fehlen oder sind unbekannt: {sorted(set(values) ^ expected)}")
    return Profile(**values)


def value_function(outcomes, profile):
    """Rescaled bounded exponential family; slopes at zero are 1 and lambda.

    x is a horizon return minus the horizon reference, both in fractions of wealth.
    This is not the gain/loss-ratio score used by the legacy trading module.
    """
    x = np.asarray(outcomes, dtype=float)
    if not np.isfinite(x).all():
        raise ValueError("Ergebnisse müssen endlich sein.")
    result = np.empty_like(x)
    positive = x >= 0
    result[positive] = -np.expm1(-profile.gain_curvature * x[positive]) / profile.gain_curvature
    result[~positive] = profile.loss_aversion * np.expm1(profile.loss_curvature * x[~positive]) / profile.loss_curvature
    return result


def inverse_value(utility, profile):
    if not math.isfinite(utility) or not -profile.loss_aversion / profile.loss_curvature < utility < 1 / profile.gain_curvature:
        raise ValueError("Sicherheitsäquivalent außerhalb des numerisch invertierbaren Wertebereichs.")
    if utility >= 0:
        return -math.log1p(-profile.gain_curvature * utility) / profile.gain_curvature
    return math.log1p(profile.loss_curvature * utility / profile.loss_aversion) / profile.loss_curvature


def probability_weight(probability, gamma):
    p = np.asarray(probability, dtype=float)
    return p ** gamma / (p ** gamma + (1 - p) ** gamma) ** (1 / gamma)


def cpt_utility(returns, profile):
    outcomes = np.asarray(returns, dtype=float) - profile.reference_return
    if outcomes.ndim != 1 or len(outcomes) == 0 or not np.isfinite(outcomes).all():
        raise ValueError("CPT benötigt eine endliche, nichtleere Szenarioverteilung.")
    total = 0.
    for values, gamma in ((np.sort(outcomes[outcomes >= 0])[::-1], profile.probability_weighting_gains),
                          (np.sort(outcomes[outcomes < 0]), profile.probability_weighting_losses)):
        if len(values):
            cumulative = np.arange(1, len(values) + 1) / len(outcomes)
            weights = probability_weight(cumulative, gamma) - probability_weight(np.r_[0., cumulative[:-1]], gamma)
            total += float(weights @ value_function(values, profile))
    return total


def certainty_equivalent(returns, profile):
    return profile.reference_return + inverse_value(cpt_utility(returns, profile), profile)


def validate_returns(data):
    if not isinstance(data.index, pd.DatetimeIndex) or data.index.hasnans or not data.index.is_unique or not data.index.is_monotonic_increasing:
        raise ValueError("Renditen benötigen eindeutige, aufsteigende Datumswerte.")
    if not 1 <= len(data.columns) <= 4 or not data.columns.is_unique or len(data) == 0:
        raise ValueError("Eine bis vier eindeutig benannte Risikoanlagen erforderlich.")
    for name in data.columns:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9^][A-Za-z0-9.^=:_-]{0,79}", name) or name.upper() == "CASH":
            raise ValueError("Ungültiger Anlagename oder reservierte Bezeichnung CASH.")
    values = data.to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values <= -1).any():
        raise ValueError("Tagesrenditen müssen vollständig, endlich und größer als -100% sein.")
    return data.astype(float)


def load_returns(path, declared_currency, profile):
    if declared_currency != profile.base_currency:
        raise ValueError("Deklarierte Eingabewährung muss zur Profil-Basiswährung passen; keine automatische Währungsumrechnung.")
    with Path(path).open(encoding="utf-8", newline="") as stream:
        header = next(csv.reader(stream), [])
    if not header or header[0] != "Date" or len(set(header)) != len(header):
        raise ValueError("CSV benötigt Date als erste Spalte und eindeutige Spaltennamen.")
    data = pd.read_csv(path, index_col=0, parse_dates=True)
    return validate_returns(data)


def historical_scenarios(data, profile):
    if len(data) != profile.lookback_sessions:
        raise ValueError("Szenariohistorie muss exakt dem vorab festgelegten Fenster entsprechen.")
    values = validate_returns(data).to_numpy()
    blocks = values.reshape(-1, profile.horizon_sessions, values.shape[1])
    with np.errstate(over="raise", invalid="raise"):
        try:
            result = np.prod(1 + blocks, axis=1) - 1
        except FloatingPointError as error:
            raise ValueError("Numerischer Überlauf in Horizontszenarien.") from error
    if not np.isfinite(result).all():
        raise ValueError("Horizontszenarien sind nicht endlich.")
    return np.column_stack([result, np.full(len(result), profile.cash_horizon_return)])


def equal_allocation(assets, profile):
    each = min(min(assets / (assets + 1), 1 - profile.min_cash_weight) / assets, profile.max_asset_weight)
    return np.r_[np.full(assets, each), 1 - assets * each]


def candidate_weights(assets, profile):
    if not 1 <= assets <= 4:
        raise ValueError("Eine bis vier Risikoanlagen unterstützt.")
    units = round(1 / profile.weight_step)
    if math.comb(units + assets, assets) > 50000:
        raise ValueError("Gewichtsgitter zu groß; gröberen Schritt oder weniger Anlagen wählen.")
    points = []
    def visit(prefix, remaining, slots):
        if slots == 0:
            weight = np.asarray(prefix + [remaining], dtype=float) / units
            if max(weight[:-1]) <= profile.max_asset_weight + 1e-12 and weight[-1] >= profile.min_cash_weight - 1e-12:
                points.append(weight)
            return
        for amount in range(remaining + 1):
            visit(prefix + [amount], remaining - amount, slots - 1)
    visit([], units, assets)
    points += [equal_allocation(assets, profile), np.r_[np.zeros(assets), 1.]]
    return np.unique(np.round(np.asarray(points), 14), axis=0)


def execution_scale(targets, current, cost_bps):
    """Exact proportional risky-leg costs: k + c * sum(abs(k*w-q)) = 1."""
    target = np.asarray(targets, dtype=float)
    scalar = target.ndim == 1
    target = np.atleast_2d(target)
    current = np.asarray(current, dtype=float)
    if target.ndim != 2 or current.ndim != 1 or target.shape[1:] != current.shape or not math.isfinite(cost_bps) or not 0 <= cost_bps < 10000:
        raise ValueError("Ungültige Kosten-/Gewichtsdimension.")
    if not np.isfinite(target).all() or not np.isfinite(current).all() or (target < -1e-12).any() or (current < -1e-12).any() or not np.allclose(target.sum(axis=1), 1) or not np.isclose(current.sum(), 1):
        raise ValueError("Gewichte müssen endlich, nichtnegativ und vollständig investiert sein.")
    if cost_bps == 0:
        result = np.ones(len(target))
    else:
        low = np.zeros(len(target)); high = np.ones(len(target)); cost = cost_bps / 10000
        for _ in range(54):
            mid = (low + high) / 2
            residual = mid + cost * np.abs(mid[:, None] * target[:, :-1] - current[:-1]).sum(axis=1) - 1
            high = np.where(residual > 0, mid, high); low = np.where(residual <= 0, mid, low)
        result = (low + high) / 2
        result[np.max(np.abs(target - current), axis=1) < 1e-14] = 1.
    return float(result[0]) if scalar else result


def mean_variance_frontier(means, variances):
    order = np.lexsort((-np.asarray(means), np.asarray(variances)))
    frontier = []; best = -np.inf
    for index in order:
        if means[index] > best + 1e-12:
            frontier.append(int(index)); best = means[index]
    return np.asarray(frontier, dtype=int)


def candidate_statistics(scenarios, profile, weights, current):
    scale = execution_scale(weights, current, profile.transaction_cost_bps)
    returns = (1 + scenarios @ weights.T) * scale - 1
    utilities = np.array([cpt_utility(column, profile) for column in returns.T])
    equivalent = np.array([profile.reference_return + inverse_value(value, profile) for value in utilities])
    return pd.DataFrame({"CPT Value": utilities, "CE Return": equivalent,
                         "Mean Return": returns.mean(axis=0), "Variance": returns.var(axis=0),
                         "Loss Probability": (returns < -1e-12).mean(axis=0),
                         "Target Shortfall Probability": (returns < profile.reference_return - 1e-12).mean(axis=0),
                         "Estimated Cost Fraction": 1 - scale, "Cash Weight": weights[:, -1]})


def select_best(statistics, weights, allowed=None):
    allowed = np.arange(len(weights)) if allowed is None else np.asarray(allowed)
    best = statistics.loc[allowed, "CPT Value"].max()
    tied = [int(i) for i in allowed if statistics.loc[i, "CPT Value"] >= best - 1e-12]
    return min(tied, key=lambda i: (statistics.loc[i, "Estimated Cost Fraction"], -weights[i, -1], tuple(weights[i])))


def optimize(scenarios, profile, weights, current):
    statistics = candidate_statistics(scenarios, profile, weights, current)
    frontier = mean_variance_frontier(statistics["Mean Return"].to_numpy(), statistics["Variance"].to_numpy())
    statistics["On MV Frontier"] = statistics.index.isin(frontier)
    return {"statistics": statistics, "cpt_index": select_best(statistics, weights),
            "frontier_index": select_best(statistics, weights, frontier)}


def backtest(data, profile):
    """Decide at close t, execute at close t+1, earn target-weight returns from t+2.

    Costs are estimated with weights known at t; actual execution costs use the
    drifted weights at t+1. No t+1 observation enters the decision at t.
    """
    data = validate_returns(data)
    length = profile.lookback_sessions; horizon = profile.horizon_sessions
    periods = (len(data) - length - 1) // horizon
    if periods < profile.min_evaluation_periods:
        raise ValueError("Zu wenig Daten für die vorab festgelegte Historie und vollständige Prüfperioden.")
    end = length + periods * horizon
    assets = len(data.columns); grid = candidate_weights(assets, profile)
    cash = np.r_[np.zeros(assets), 1.]; equal = equal_allocation(assets, profile)
    states = {name: {"wealth": 1., "weights": cash.copy(), "peak": 1., "period": None} for name in POLICIES}
    daily = []; decisions = []; realized = []
    def plan(index):
        scenarios = historical_scenarios(data.iloc[index - length + 1:index + 1], profile)
        for name, state in states.items():
            if name in POLICIES[:2]:
                choice = optimize(scenarios, profile, grid, state["weights"])
                picked = choice["cpt_index" if name == POLICIES[0] else "frontier_index"]
                target = grid[picked].copy(); stats = choice["statistics"].loc[picked]
            else:
                target = equal.copy() if name == POLICIES[2] else cash.copy()
                stats = candidate_statistics(scenarios, profile, target[None, :], state["weights"]).iloc[0]
            record = {"Strategy": name, "Decision Date": str(data.index[index].date()),
                      "Execution Date": str(data.index[index + 1].date()),
                      "Training Start": str(data.index[index - length + 1].date()),
                      "Training End": str(data.index[index].date()),
                      **{key: float(stats[key]) for key in ("CPT Value", "CE Return", "Target Shortfall Probability", "Estimated Cost Fraction")},
                      **{f"Weight_{asset}": float(weight) for asset, weight in zip([*data.columns, "CASH"], target)}}
            state["pending"] = {"target": target, "decision": record}
            decisions.append(record)
    def close_period(name, state, wealth, index):
        start = state["period"]
        if start is not None:
            realized.append({"Strategy": name, "Decision Date": start["decision"],
                             "Execution Date": start["execution"], "End Date": str(data.index[index].date()),
                             "Sessions": horizon, "Net Return": wealth / start["before_cost"] - 1})
            state["period"] = None
    anchor = length - 1
    plan(anchor)
    for name in POLICIES:
        daily.append({"Date": data.index[anchor], "Strategy": name, "Equity": 1., "Return": 0., "Drawdown": 0., "Fee Units": 0.})
    for index in range(length, end + 1):
        returns = np.r_[data.iloc[index].to_numpy(dtype=float), profile.cash_daily_return]
        execute = (index - length) % horizon == 0 and index < end
        for name, state in states.items():
            previous = state["wealth"]
            growth = float(state["weights"] @ (1 + returns))
            wealth = previous * growth
            if not math.isfinite(wealth) or wealth <= 0:
                raise ValueError("Nichtpositive oder nichtendliche Portfoliowerte.")
            state["weights"] = state["weights"] * (1 + returns) / growth
            fee = 0.
            if execute:
                close_period(name, state, wealth, index)
                pending = state.pop("pending")
                scale = execution_scale(pending["target"], state["weights"], profile.transaction_cost_bps)
                fee = wealth * (1 - scale)
                state["period"] = {"before_cost": wealth, "decision": pending["decision"]["Decision Date"],
                                   "execution": str(data.index[index].date())}
                pending["decision"]["Actual Execution Cost Fraction"] = 1 - scale
                wealth *= scale; state["weights"] = pending["target"].copy()
            state["wealth"] = wealth; state["peak"] = max(state["peak"], wealth)
            daily.append({"Date": data.index[index], "Strategy": name, "Equity": wealth,
                          "Return": wealth / previous - 1, "Drawdown": wealth / state["peak"] - 1, "Fee Units": fee})
            if index == end: close_period(name, state, wealth, index)
        if index + 1 < end and (index - anchor) % horizon == 0:
            plan(index)
    curves = pd.DataFrame(daily).set_index("Date")
    period_table = pd.DataFrame(realized); summary = []
    for name, curve in curves.groupby("Strategy", sort=False):
        returns = curve.Return.iloc[1:]; excess = returns - profile.cash_daily_return
        sd = float(excess.std()); net = period_table.loc[period_table.Strategy == name, "Net Return"].to_numpy()
        count = max(1, math.ceil(.05 * len(net)))
        summary.append({"Strategy": name, "Total Return": float(curve.Equity.iloc[-1] - 1),
                        "CAGR Sessions Annualized": float(curve.Equity.iloc[-1] ** (profile.sessions_per_year / len(returns)) - 1),
                        "Annual Volatility": float(returns.std() * math.sqrt(profile.sessions_per_year)),
                        "Sharpe Excess Cash": float(excess.mean() / sd * math.sqrt(profile.sessions_per_year)) if sd > 1e-12 else None,
                        "Max Drawdown": float(curve.Drawdown.min()), "Completed Periods": len(net),
                        "Realized CPT Value": cpt_utility(net, profile), "Realized CE Return": certainty_equivalent(net, profile),
                        "Target Shortfall Probability": float((net < profile.reference_return - 1e-12).mean()),
                        "Loss Probability": float((net < -1e-12).mean()), "Worst 5% Mean Period Return": float(np.sort(net)[:count].mean()),
                        "Fees Initial Capital Units": float(curve["Fee Units"].sum())})
    return {"curves": curves, "decisions": pd.DataFrame(decisions), "periods": period_table,
            "summary": pd.DataFrame(summary), "metadata": {"complete_periods": periods,
            "evaluation_anchor": str(data.index[anchor].date()), "evaluation_end": str(data.index[end].date()),
            "unused_tail_sessions": len(data) - end - 1, "candidate_count": len(grid),
            "scenario_count_per_decision": length // horizon, "execution_lag_sessions": 1}}


def demo_returns():
    rng = np.random.default_rng(1729); count = 2521
    market = rng.normal(.0002, .007, count)
    a = .00008 + market + rng.normal(0, .004, count)
    b = .00003 + .3 * market + rng.normal(0, .003, count)
    c = -.00005 + .6 * market + rng.normal(0, .005, count)
    a[rng.random(count) < .008] -= .06
    c[rng.random(count) < .008] += .06
    return pd.DataFrame({"ASSET_A": a, "ASSET_B": b, "ASSET_C": c},
                        index=pd.bdate_range("2016-01-04", periods=count))


def run_research(data, profile, output, synthetic):
    result = backtest(data, profile)
    assets = [*data.columns, "CASH"]; grid = candidate_weights(len(data.columns), profile)
    cash = np.r_[np.zeros(len(data.columns)), 1.]
    scenarios = historical_scenarios(data.iloc[-profile.lookback_sessions:], profile)
    latest = optimize(scenarios, profile, grid, cash)
    candidates = latest["statistics"].copy()
    for index, asset in enumerate(assets): candidates[f"Weight_{asset}"] = grid[:, index]
    latest_choices = {name: {asset: float(weight) for asset, weight in zip(assets, grid[latest[key]])}
                      for name, key in ((POLICIES[0], "cpt_index"), (POLICIES[1], "frontier_index"))}
    metadata = {"research_version": __version__, "profile": asdict(profile), "profile_personally_calibrated": False,
                "synthetic_data": synthetic, "independent_unseen_data_verified": False,
                "assumed_input_currency": profile.base_currency, "automatic_currency_conversion": False,
                "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "data_sha256": hashlib.sha256(data.to_csv(float_format="%.17g").encode()).hexdigest(),
                "created_utc": datetime.now(timezone.utc).isoformat(), **result["metadata"],
                "asof_research_date": str(data.index[-1].date()),
                "search_scope": "finite feasible grid plus fixed baseline allocations; no continuous global optimum claim",
                "asof_research_choices_from_new_cash": latest_choices,
                "limitation": "Illustrative preferences and scenario assumptions; not a paper replication or evidence of investment outperformance."}
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    for name in ("curves", "decisions", "periods", "summary"):
        result[name].to_csv(output / f"portfolio_{name}.csv", index=name == "curves")
    candidates.to_csv(output / "portfolio_candidates_asof.csv", index=False)
    (output / "portfolio_metadata.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    report = [f"CPT Portfolio Research v{__version__}",
              "Forschungsprofil: nicht persönlich kalibriert. Keine Orderanweisung.",
              "Datengrundlage: " + ("ausschließlich synthetisch (Seed 1729)." if synthetic else "deklarierte Tages-Gesamtrenditen in gemeinsamer Basiswährung; Herkunft nicht automatisch verifiziert."),
              f"Horizon {profile.horizon_sessions} Sitzungen; Referenz {profile.reference_return:.2%}; Cash {profile.cash_horizon_return:.2%} je Horizont.",
              f"{result['metadata']['complete_periods']} vollständige Prüfperioden; {result['metadata']['scenario_count_per_decision']} historische Szenarien je Entscheidung.",
              "Schlusskursentscheidung t, Ausführung zum Schlusskurs t+1, neue Gewichte wirken ab t+2; Kosten mit tatsächlich gedrifteten Gewichten.",
              "Keine Parameteroptimierung anhand der Prüfperioden. Keine Unabhängigkeits- oder Signifikanzbestätigung."]
    for row in result["summary"].to_dict(orient="records"):
        report.append(f"{row['Strategy']}: Rendite {row['Total Return']:.2%}; MaxDD {row['Max Drawdown']:.2%}; Horizont-Sicherheitsäquivalent {row['Realized CE Return']:.2%}; Zielverfehlungsquote {row['Target Shortfall Probability']:.1%}.")
    report += ["Ein größerer zulässiger Kandidatensatz erzielt im Schätzfenster konstruktionsbedingt keinen niedrigeren maximalen CPT-Wert; das belegt keine spätere Mehrrendite.",
               "Schätzungen seltener Verluste aus wenigen Szenarien sind unsicher. Cash kann die zulässige bevorzugte Lösung sein.",
               "Aktuelle Forschungsgewichte aus Cash (keine bestehenden persönlichen Positionen berücksichtigt):", json.dumps(latest_choices, ensure_ascii=False)]
    (output / "portfolio_report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    if synthetic: data.to_csv(output / "synthetic_returns.csv", index_label="Date", float_format="%.17g")
    print("\n".join(report)); print("Dateien:", output.resolve())
    return result


def cli(argv=None):
    parser = argparse.ArgumentParser(description="Getrennte CPT-Portfoliostudie mit ausdrücklich angegebenem Forschungsprofil.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--profile", type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Ausschließlich synthetische Daten verwenden")
    source.add_argument("--returns-csv", type=Path)
    parser.add_argument("--input-currency", help="Explizite Deklaration der bereits einheitlichen CSV-Basiswährung")
    parser.add_argument("--output-dir", type=Path, default=Path("output/cpt_portfolio"))
    args = parser.parse_args(argv)
    try:
        profile = load_profile(args.profile)
        data = demo_returns() if args.demo else load_returns(args.returns_csv, args.input_currency, profile)
        run_research(data, profile, args.output_dir, bool(args.demo))
    except (ValueError, TypeError, OSError, FloatingPointError) as error:
        print(f"Fehler: {error}", file=sys.stderr); return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
