"""Private portfolio snapshots and conservative, provenance-aware price checks.

This module never calls an optimizer, creates orders, fills prices, converts FX,
splices histories, or substitutes securities. Import size is independent of CPT's
four-risky-asset prototype limit.
"""
import argparse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd

__version__ = "0.2.0"


def read_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Doppelter JSON-Schlüssel: {key}")
            result[key] = value
        return result
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_float=Decimal, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nicht endliche JSON-Zahl")))


def fields(obj, required, optional=()):
    if not isinstance(obj, dict) or set(obj) - set(required) - set(optional) or set(required) - set(obj):
        raise ValueError("JSON-Felder fehlen oder sind unbekannt: " + ", ".join(required))


def text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} benötigt Text.")
    return value.strip()


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Datum als YYYY-MM-DD angeben.")
    return date.fromisoformat(value)


def currency(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z]{3}", value):
        raise ValueError("Währung benötigt drei Großbuchstaben.")
    return value


def amount(value, name, positive=False):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError(f"{name} benötigt eine Dezimalzahl.")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{name} ist keine Dezimalzahl.") from exc
    if not result.is_finite() or result < 0 or result > Decimal("1e18") or (positive and result == 0):
        raise ValueError(f"{name} muss endlich und {'positiv' if positive else 'nichtnegativ'} sein (maximal 1e18).")
    if result.as_tuple().exponent < -12:
        raise ValueError(f"{name} unterstützt maximal zwölf Nachkommastellen.")
    return result


def valid_isin(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", value):
        return False
    digits = "".join(str(int(c, 36)) for c in value)
    total = sum(sum(divmod(int(c) * (2 if i % 2 else 1), 10)) for i, c in enumerate(digits[::-1]))
    return total % 10 == 0


def load_portfolio(path):
    doc = read_json(path)
    fields(doc, ("schema_version", "valuation_date", "base_currency", "cash", "positions"), ("description",))
    if type(doc["schema_version"]) is not int or doc["schema_version"] != 1:
        raise ValueError("Unbekannte Depot-Schemaversion.")
    cutoff = day(doc["valuation_date"]).isoformat()
    base = currency(doc["base_currency"])
    fields(doc["cash"], ("amount", "currency"))
    if currency(doc["cash"]["currency"]) != base:
        raise ValueError("Cash und Depotbewertung benötigen dieselbe Basiswährung; keine automatische FX-Umrechnung.")
    cash = amount(doc["cash"]["amount"], "Cash")
    if not isinstance(doc["positions"], list) or not doc["positions"]:
        raise ValueError("Mindestens eine Wertpapierposition erforderlich.")
    positions, seen, securities = [], set(), Decimal(0)
    cost_complete, costs = True, Decimal(0)
    for raw in doc["positions"]:
        fields(raw, ("name", "isin", "quantity", "market_value", "currency"), ("unit_price", "average_cost", "purchase_cost"))
        isin = raw["isin"]
        if not valid_isin(isin) or isin in seen:
            raise ValueError("ISIN ungültig oder doppelt; mehrere Lose zuerst je ISIN zusammenfassen.")
        seen.add(isin)
        if currency(raw["currency"]) != base:
            raise ValueError("Alle Positionswerte müssen bereits in der Basiswährung vorliegen; keine automatische FX-Umrechnung.")
        qty = amount(raw["quantity"], "Stückzahl", positive=True)
        value = amount(raw["market_value"], "Positionswert")
        row = dict(name=text(raw["name"], "Name"), isin=isin, quantity=str(qty), market_value=str(value), currency=base)
        for key in ("unit_price", "average_cost", "purchase_cost"):
            if key in raw:
                row[key] = str(amount(raw[key], key))
        row["rounding_checks"] = {}
        for price_key, total_key in (("unit_price", "market_value"), ("average_cost", "purchase_cost")):
            if price_key in row and total_key in row:
                unit = Decimal(row[price_key]); total = Decimal(row[total_key])
                # Input decimal places declare displayed precision, not economic accuracy.
                unit_half = Decimal(1).scaleb(unit.as_tuple().exponent) / 2
                qty_half = Decimal(1).scaleb(qty.as_tuple().exponent) / 2 if qty.as_tuple().exponent < 0 else Decimal(0)
                value_half = Decimal(1).scaleb(total.as_tuple().exponent) / 2
                bound = qty * unit_half + unit * qty_half + unit_half * qty_half + value_half
                difference = total - qty * unit
                row["rounding_checks"][price_key] = {"difference": str(difference), "display_rounding_bound": str(bound),
                                                       "compatible_with_display_rounding": abs(difference) <= bound}
        securities += value
        if "purchase_cost" in row:
            costs += Decimal(row["purchase_cost"])
            row["value_minus_cost"] = str(value - Decimal(row["purchase_cost"]))
        else:
            cost_complete = False
        positions.append(row)
    total = securities + cash
    if total <= 0:
        raise ValueError("Der gesamte bewertete Bestand muss positiv sein.")
    for row in positions:
        row["weight_including_cash"] = float(Decimal(row["market_value"]) / total)
        row["weight_in_securities"] = float(Decimal(row["market_value"]) / securities) if securities else None
    return {"schema_version": 1, "private": True, "valuation_date": cutoff, "base_currency": base,
            "cash": {"amount": str(cash), "currency": base, "weight_including_cash": float(cash / total)},
            "position_count": len(positions), "securities_value": str(securities), "total_value": str(total),
            "purchase_cost": str(costs) if cost_complete else None,
            "securities_value_minus_cost": str(securities - costs) if cost_complete else None,
            "positions": positions, "performance_return_calculated": False}


def load_sources(path, portfolio):
    doc = read_json(path)
    fields(doc, ("schema_version", "sources"))
    if type(doc["schema_version"]) is not int or doc["schema_version"] != 1 or not isinstance(doc["sources"], list):
        raise ValueError("Ungültiges Quellenverzeichnis.")
    held = {p["isin"] for p in portfolio["positions"]}
    seen, primaries, sources = set(), set(), []
    for raw in doc["sources"]:
        fields(raw, ("source_id", "isin", "symbol", "currency", "venue", "provider", "source_url", "identity_source", "price_kind", "primary"), ("history_file",))
        row = dict(raw)
        source_id = row["source_id"]
        if not isinstance(source_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", source_id) or source_id in seen:
            raise ValueError("Quellen-ID ungültig oder doppelt.")
        seen.add(source_id)
        if row["isin"] not in held:
            raise ValueError("Jede Kursquelle muss eine ISIN des Bestands betreffen.")
        if currency(row["currency"]) != portfolio["base_currency"]:
            raise ValueError("Kursquelle und Depot benötigen dieselbe Währung; keine automatische FX-Umrechnung.")
        for key in ("symbol", "venue", "provider", "source_url", "identity_source"):
            row[key] = text(row[key], key)
        if not re.fullmatch(r"[A-Za-z0-9^][A-Za-z0-9.^=:_-]{0,79}", row["symbol"]):
            raise ValueError("Ungültiges Börsensymbol.")
        if row["price_kind"] not in ("market_close", "nav") or type(row["primary"]) is not bool:
            raise ValueError("Kursart oder Kennzeichnung der Hauptquelle ungültig.")
        if row["primary"]:
            if row["isin"] in primaries:
                raise ValueError("Je ISIN ist höchstens eine Hauptquelle zulässig; keine automatische Auswahl oder Verbindung.")
            primaries.add(row["isin"])
        if "history_file" in row:
            row["history_file"] = str((Path(path).resolve().parent / text(row["history_file"], "history_file")).resolve())
        sources.append(row)
    return sources


def download_yahoo(source, start, cutoff, cache_dir):
    """Only a configured public symbol is transmitted; holdings never enter requests."""
    if source["provider"] != "yahoo" or source["price_kind"] != "market_close":
        raise ValueError("Automatischer Abruf unterstützt Yahoo-Schlusskurse; andere Quellen als lokale Historie bereitstellen.")
    import yfinance as yf
    yf.set_tz_cache_location(str(Path(cache_dir) / "yfinance_cache"))
    ticker = yf.Ticker(source["symbol"])
    h = ticker.history(start=start.isoformat(), end=(cutoff + timedelta(days=1)).isoformat(),
                       auto_adjust=False, back_adjust=False, actions=True, repair=False,
                       keepna=True, timeout=20, raise_errors=True)
    if h.empty:
        raise ValueError("Abruf ohne Daten; dies ist kein Nachweis fehlender Historie oder eines Delistings.")
    meta = ticker.history_metadata
    if meta.get("currency") != source["currency"] or meta.get("symbol") != source["symbol"]:
        raise ValueError("Anbieter-Symbol oder Kurswährung widerspricht der Quellenzuordnung.")
    observations = []
    for stamp, values in h.iterrows():
        row = {"date": stamp.date().isoformat()}
        for old, new in (("Close", "close"), ("Adj Close", "adjusted_close"), ("Volume", "volume")):
            if old in h:
                row[new] = None if pd.isna(values[old]) else float(values[old])
        observations.append(row)
    return {"schema_version": 1, "isin": source["isin"], "symbol": source["symbol"],
            "currency": meta["currency"], "price_kind": source["price_kind"], "provider": source["provider"],
            "retrieved_at": datetime.now(timezone.utc).isoformat(), "currency_evidence": "provider_metadata",
            "observations": observations}


def load_history(doc, source, cutoff):
    fields(doc, ("schema_version", "isin", "symbol", "currency", "price_kind", "provider", "observations"),
           ("retrieved_at", "currency_evidence", "notes"))
    if type(doc["schema_version"]) is not int or doc["schema_version"] != 1:
        raise ValueError("Unbekannte Kurs-Schemaversion.")
    for key in ("isin", "symbol", "currency", "price_kind", "provider"):
        if doc[key] != source[key]:
            raise ValueError(f"Historie und Quellenzuordnung widersprechen sich: {key}.")
    if not isinstance(doc["observations"], list) or not doc["observations"]:
        raise ValueError("Leere Historie; Datenabdeckung ist nicht nachgewiesen.")
    dates, rows, future = [], [], 0
    for raw in doc["observations"]:
        fields(raw, ("date", "close"), ("adjusted_close", "volume"))
        stamp = day(raw["date"])
        # Validate even future rows structurally, but never let them affect checks.
        row = {}
        for key in ("close", "adjusted_close", "volume"):
            value = raw.get(key)
            if value is not None:
                if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
                    raise ValueError("Kurs- und Volumendaten benötigen Zahlen oder null.")
                value = float(value)
                if not np.isfinite(value):
                    raise ValueError("Kursdaten enthalten nicht endliche Werte.")
            row[key] = value
        if stamp > cutoff:
            future += 1
            continue
        dates.append(pd.Timestamp(stamp)); rows.append(row)
    if not dates:
        raise ValueError("Keine Kurse bis zum Bewertungsstichtag.")
    index = pd.DatetimeIndex(dates)
    if index.has_duplicates or not index.is_monotonic_increasing:
        raise ValueError("Kursdaten benötigen eindeutige, aufsteigende Tagesdaten.")
    return pd.DataFrame(rows, index=index, dtype=float), future


def longest_run(mask):
    current = best = 0
    for value in mask:
        current = current + 1 if value else 0
        best = max(best, current)
    return best


def check_history(frame, cutoff, kind, currency_evidence=None):
    valid = frame.close.notna() & (frame.close > 0)
    adj_valid = frame.adjusted_close.notna() & (frame.adjusted_close > 0)
    same = frame.close.eq(frame.close.shift()) & valid & valid.shift(fill_value=False)
    invalid_adj = frame.adjusted_close.notna() & (frame.adjusted_close <= 0)
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        changes = frame.adjusted_close.where(adj_valid).pct_change(fill_method=None)
    jumps = changes.abs() > .30
    invalid_returns = changes.notna() & (~np.isfinite(changes) | (changes <= -1))
    blocks, warnings = [], []
    if not valid.all(): blocks.append("missing_or_nonpositive_close")
    if not adj_valid.all(): blocks.append("missing_or_nonpositive_adjusted_close")
    if longest_run(same) >= 10: blocks.append("long_constant_close_stretch")
    if jumps.any(): blocks.append("large_adjusted_return_requires_independent_review")
    if invalid_returns.any(): blocks.append("nonfinite_or_minus_100_percent_adjusted_return")
    if kind == "nav": blocks.append("nav_is_not_an_executable_market_close")
    if currency_evidence != "provider_metadata": warnings.append("currency_is_declared_not_provider_checked")
    zero_vol = int((frame.volume.isna() | (frame.volume <= 0)).sum())
    if zero_vol / len(frame) > .20: warnings.append("many_zero_or_missing_volume_rows")
    if (frame.volume.dropna() < 0).any(): blocks.append("negative_volume")
    if len(frame) > 1 and (np.diff(frame.index.values).astype("timedelta64[D]").astype(int) > 7).any():
        warnings.append("observed_quote_gap_over_seven_calendar_days")
    last = frame.index[valid].max() if valid.any() else None
    if last is None or (cutoff - last.date()).days > 7: warnings.append("last_close_over_seven_calendar_days_before_snapshot")
    return {"row_count": len(frame), "first_valid_close": frame.index[valid].min().date().isoformat() if valid.any() else None,
            "last_valid_close": last.date().isoformat() if last is not None else None,
            "valid_close_rows": int(valid.sum()), "valid_adjusted_close_rows": int(adj_valid.sum()),
            "missing_adjusted_close_rows": int(frame.adjusted_close.isna().sum()),
            "nonpositive_adjusted_close_rows": int(invalid_adj.sum()),
            "longest_constant_close_transitions": longest_run(same), "zero_or_missing_volume_rows": zero_vol,
            "large_adjusted_returns": [{"date": stamp.date().isoformat(), "return": float(changes.loc[stamp]) if np.isfinite(changes.loc[stamp]) else None} for stamp in frame.index[jumps]],
            "blocking_flags": blocks, "warnings": warnings, "coverage_is_quality_approval": False}


def compare_histories(primary_source, primary, other_source, other):
    if any(primary_source[key] != other_source[key] for key in ("isin", "currency")):
        raise ValueError("Ein Quellenvergleich benötigt dieselbe ISIN und dieselbe Währung.")
    comparable = primary_source["price_kind"] == other_source["price_kind"]
    joined = pd.concat([primary.close.rename("primary"), other.close.rename("secondary")], axis=1).dropna()
    joined = joined.loc[(joined > 0).all(axis=1)]
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        relative = (joined.secondary / joined.primary - 1).abs()
    finite_differences = bool(np.isfinite(relative).all())
    independent = primary_source["provider"].casefold() != other_source["provider"].casefold()
    return {"isin": primary_source["isin"], "primary_source": primary_source["source_id"],
            "secondary_source": other_source["source_id"], "different_declared_provider": independent,
            "same_price_kind": comparable, "same_venue": primary_source["venue"] == other_source["venue"],
            "overlapping_dates": len(joined), "first_overlap": joined.index.min().date().isoformat() if len(joined) else None,
            "last_overlap": joined.index.max().date().isoformat() if len(joined) else None,
            "median_absolute_relative_difference": float(relative.median()) if len(joined) and comparable and finite_differences else None,
            "max_absolute_relative_difference": float(relative.max()) if len(joined) and comparable and finite_differences else None,
            "dates_over_two_percent_difference": [stamp.date().isoformat() for stamp in joined.index[relative > .02]] if comparable else [],
            "status": ("different_price_kinds_no_price_equality_test" if not comparable else
                       "no_overlap" if not len(joined) else
                       "disagreement_requires_review" if (relative > .02).any() else "no_large_difference_in_observed_overlap"),
            "automatically_resolves_primary_quality_flags": False,
            "note": "Same provider is not an independent source. Different venues can close at different times. Two percent is a diagnostic threshold, not a trading tolerance. No replacement or history splicing."}


def joint_coverage(histories, held):
    available = {isin: frame for isin, frame in histories.items() if isin in held}
    result = {"required_positions": len(held), "available_primary_series": len(available),
              "all_positions_included": set(available) == held, "forward_filled": False,
              "missing_primary_isins": sorted(held - set(available)),
              "calendar": "Union of observed primary quote dates; not a certified exchange calendar"}
    if not available:
        return result
    panel = pd.concat({isin: frame.close.where(frame.close > 0) for isin, frame in available.items()}, axis=1).sort_index()
    complete = panel.notna().all(axis=1)
    adj = pd.concat({isin: frame.adjusted_close.where(frame.adjusted_close > 0) for isin, frame in available.items()}, axis=1).sort_index()
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        changes = adj.pct_change(fill_method=None)
    returns = (changes.notna() & np.isfinite(changes) & (changes > -1)).all(axis=1)
    result.update(first_complete_price_date=panel.index[complete].min().date().isoformat() if complete.any() else None,
                  last_complete_price_date=panel.index[complete].max().date().isoformat() if complete.any() else None,
                  complete_price_dates=int(complete.sum()), complete_adjacent_adjusted_return_rows=int(returns.sum()),
                  longest_complete_adjusted_return_run=longest_run(returns))
    return result


def profile_requirements(path):
    profile = read_json(path)
    for key in ("lookback_sessions", "horizon_sessions", "min_evaluation_periods"):
        if type(profile.get(key)) is not int or profile[key] <= 0:
            raise ValueError("Profil enthält ungültige Datenanforderungen.")
    count = profile["lookback_sessions"] + profile["horizon_sessions"] * profile["min_evaluation_periods"] + 1
    return {"minimum_return_rows": count, "minimum_price_points": count + 1,
            "lookback_sessions": profile["lookback_sessions"], "horizon_sessions": profile["horizon_sessions"],
            "min_evaluation_periods": profile["min_evaluation_periods"], "profile_modified": False}


def write_json(path, value):
    def default(obj):
        if isinstance(obj, Decimal): return str(obj)
        raise TypeError(type(obj).__name__)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False, default=default) + "\n", encoding="utf-8")


def audit(portfolio_path, sources_path, output_dir, profile_path=None, download=False, start=None):
    portfolio = load_portfolio(portfolio_path)
    sources = load_sources(sources_path, portfolio) if sources_path else []
    requirements = profile_requirements(profile_path) if profile_path else None
    if profile_path:
        profile = read_json(profile_path)
        if "base_currency" in profile and profile["base_currency"] != portfolio["base_currency"]:
            raise ValueError("Profil und Depot benötigen dieselbe Basiswährung.")
    cutoff = day(portfolio["valuation_date"])
    if download and (start is None or day(start) > cutoff):
        raise ValueError("Beim Abruf ist --start bis einschließlich Bewertungsstichtag erforderlich.")
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    reports, frames, primary_frames = [], {}, {}
    for source in sources:
        row = {k: v for k, v in source.items() if k != "history_file"}
        try:
            if "history_file" in source:
                doc = read_json(source["history_file"])
            elif download:
                doc = download_yahoo(source, day(start), cutoff, output / "cache")
                write_json(output / "histories" / (source["source_id"] + ".json"), doc)
            else:
                raise ValueError("Kein history_file angegeben und kein Abruf aktiviert.")
            frame, excluded = load_history(doc, source, cutoff)
            row.update(status="checked", future_observations_excluded=excluded,
                       retrieved_at=doc.get("retrieved_at"), currency_evidence=doc.get("currency_evidence", "declared"),
                       quality=check_history(frame, cutoff, source["price_kind"], doc.get("currency_evidence")))
            frames[source["source_id"]] = frame
            if source["primary"]: primary_frames[source["isin"]] = frame
        except (ValueError, OSError, ImportError, RuntimeError) as exc:
            row.update(status="unavailable_or_invalid_not_zero_history", error=str(exc))
        except Exception as exc:
            # Provider failures must never erase the rest of the imported inventory.
            row.update(status="provider_or_parse_error_not_zero_history", error=f"{type(exc).__name__}: {exc}")
        reports.append(row)
    crosschecks = []
    for source in sources:
        if source["primary"] or source["source_id"] not in frames: continue
        primary = next((p for p in sources if p["primary"] and p["isin"] == source["isin"]), None)
        if primary and primary["source_id"] in frames:
            crosschecks.append(compare_histories(primary, frames[primary["source_id"]], source, frames[source["source_id"]]))
    held = {p["isin"] for p in portfolio["positions"]}
    coverage = joint_coverage(primary_frames, held)
    if requirements:
        coverage["profile_minimum_length_met_for_all_positions"] = bool(coverage["all_positions_included"] and
            coverage.get("longest_complete_adjusted_return_run", 0) >= requirements["minimum_return_rows"])
    report = {"data_import_version": __version__, "private": True, "purpose": "Inventory and data quality only",
              "portfolio": portfolio, "sources": reports, "crosschecks": crosschecks, "joint_coverage": coverage,
              "profile_requirements": requirements, "optimization_run": False, "orders_created": False,
              "ready_for_optimization": False,
              "limitations": ["No price filling, FX conversion, proxies, source substitution or history splicing.",
                              "Snapshot purchase-cost differences are not time-weighted portfolio performance.",
                              "ISIN-to-listing evidence is explicit input; metadata alone does not certify identity or corporate-action continuity.",
                              "Provider-adjusted close is not independently certified total-return data.",
                              "Cash is a snapshot balance; no historical cash interest is assumed.",
                              "An imported 17-asset inventory does not extend the CPT optimizer's four-risky-asset limit."]}
    write_json(output / "portfolio_normalized.json", portfolio)
    write_json(output / "data_quality_report.json", report)
    lines = [f"Portfolio Data v{__version__} – {portfolio['valuation_date']}",
             f"Positionen: {portfolio['position_count']}; Wertpapiere: {portfolio['securities_value']} {portfolio['base_currency']}",
             f"Cash: {portfolio['cash']['amount']} {portfolio['base_currency']} ({portfolio['cash']['weight_including_cash']:.2%}); Gesamt: {portfolio['total_value']} {portfolio['base_currency']}",
             f"Hauptquellen verfügbar: {coverage['available_primary_series']}/{coverage['required_positions']}",
             f"Gemeinsame vollständige Kurstage: {coverage.get('complete_price_dates', 0)}; Abdeckung ist keine Qualitätsfreigabe."]
    if requirements:
        lines.append(f"Unverändertes Profil: mindestens {requirements['minimum_price_points']} Kurspunkte einschließlich Prüfperioden.")
    for row in reports:
        flags = row.get("quality", {}).get("blocking_flags", [])
        lines.append(f"{row['source_id']}: {row['status']}" + ("; Prüfbedarf: " + ", ".join(flags) if flags else ""))
    lines.extend(["Keine Optimierung oder Orders. Persönliche Bestände bleiben Bestandteil der lokalen Dateien.",
                  "Kostenvergleich ist keine zeitgewichtete Depotrendite; tatsächliche Transaktionen fehlen."])
    (output / "data_quality_report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def cli(argv=None):
    parser = argparse.ArgumentParser(description="Lokaler Portfolioimport und Kursdatenprüfung; keine Optimierung.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--portfolio-json", required=True)
    parser.add_argument("--sources-json")
    parser.add_argument("--profile", help="Unverändertes Forschungsprofil, ausschließlich zum Vergleich der benötigten Historienlänge")
    parser.add_argument("--output-dir", default="output/portfolio_data")
    parser.add_argument("--download", action="store_true", help="Fehlende lokale Historien für konfigurierte Yahoo-Symbole abrufen")
    parser.add_argument("--start", help="Erster gewünschter Kurstag, YYYY-MM-DD; nur für Abrufe")
    args = parser.parse_args(argv)
    try:
        report = audit(args.portfolio_json, args.sources_json, args.output_dir, args.profile, args.download, args.start)
    except (ValueError, OSError, TypeError) as exc:
        parser.exit(2, f"Eingabefehler: {exc}\n")
    print((Path(args.output_dir) / "data_quality_report.txt").read_text(encoding="utf-8"), end="")
    return 0


if __name__ == "__main__":
    cli()
