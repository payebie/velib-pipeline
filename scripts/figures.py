"""Graphiques du README, calculés depuis l'entrepôt (variables VELIB_DB_*).

Usage : python scripts/figures.py [--lang fr|en] [--out docs]
Demande matplotlib (pip install matplotlib).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import psycopg

from velib.config import get_settings

SERIES = "#257de0"  # emplacement 1 de la palette de référence, validé sur fond blanc
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"

LABELS = {
    "fr": {
        "bikes": "Vélos disponibles en station (stations en service)",
        "empty": "Stations vides (en service, aucun vélo)",
        "x": "Heure de Paris",
        "age_title": "Âge du dernier signal des stations installées",
        "age_x": "Minutes depuis le dernier signal (tranches de 10 min)",
        "age_y": "États de station",
        "old": "ancien seuil : 60 min",
        "new": "seuil retenu : 120 min",
        "beyond": "au-delà de 180 min : {n} états",
        "source": "Source : flux GBFS Vélib' Métropole, collecte du {start} au {end}, toutes les 5 minutes.",
        "days": ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."],
        "hour": "{d} {h}h",
    },
    "en": {
        "bikes": "Bikes available at stations (stations in service)",
        "empty": "Empty stations (in service, no bike)",
        "x": "Paris time",
        "age_title": "Age of the last report from installed stations",
        "age_x": "Minutes since last report (10-minute bins)",
        "age_y": "Station states",
        "old": "former threshold: 60 min",
        "new": "chosen threshold: 120 min",
        "beyond": "beyond 180 min: {n:,} states",
        "source": "Source: Vélib' Métropole GBFS feeds, collected every 5 minutes from {start} to {end}.",
        "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "hour": "{d} {h:02d}:00",
    },
}


def style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT_2, labelsize=9, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def fmt_int(n: float, lang: str) -> str:
    s = f"{n:,.0f}"
    return s.replace(",", "\u202f") if lang == "fr" else s


def network(conn, lang: str, out: Path) -> None:
    L = LABELS[lang]
    rows = conn.execute(
        """
        select feed_updated_at_local,
               sum(bikes_available) filter (where is_operational),
               count(*) filter (where is_empty)
        from marts.fct_station_status group by feed_updated_at_local order by 1
        """
    ).fetchall()
    t = [r[0] for r in rows]
    bikes = [r[1] for r in rows]
    empty = [r[2] for r in rows]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 6.2), sharex=True, dpi=150)
    for ax, y, title in ((a1, bikes, L["bikes"]), (a2, empty, L["empty"])):
        ax.plot(t, y, color=SERIES, linewidth=1.6)
        ax.set_title(title, loc="left", fontsize=11, color=TEXT, pad=8)
        style(ax)
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: fmt_int(v, lang)))
    a1.set_ylim(min(bikes) * 0.96, max(bikes) * 1.02)
    a2.set_ylim(0, max(empty) * 1.12)
    a2.xaxis.set_major_locator(mdates.HourLocator(byhour=range(0, 24, 6)))
    a2.xaxis.set_major_formatter(
        plt.FuncFormatter(
            lambda v, _: L["hour"].format(d=L["days"][mdates.num2date(v).weekday()], h=mdates.num2date(v).hour)
        )
    )
    a2.set_xlabel(L["x"], color=TEXT_2, fontsize=9)
    period = {"start": t[0].strftime("%d/%m %H:%M"), "end": t[-1].strftime("%d/%m %H:%M")}
    fig.text(0.01, 0.005, L["source"].format(**period), fontsize=8, color=TEXT_2)
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(out / f"reseau-38h{'' if lang == 'fr' else '-en'}.png", facecolor="white")
    plt.close(fig)


def report_age(conn, lang: str, out: Path) -> None:
    L = LABELS[lang]
    rows = conn.execute(
        """
        select least(floor(report_age_minutes / 10), 18)::int as bin, count(*)
        from marts.fct_station_status where is_installed and report_age_minutes >= 0
        group by 1 order by 1
        """
    ).fetchall()
    counts = dict(rows)
    beyond = counts.pop(18, 0)
    xs = [b * 10 + 5 for b in range(18)]
    ys = [counts.get(b, 0) for b in range(18)]
    fig, ax = plt.subplots(figsize=(10, 4.4), dpi=150)
    ax.bar(xs, ys, width=8, color=SERIES)
    style(ax)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: fmt_int(v, lang)))
    top = max(ys)
    for x, label in ((60, L["old"]), (120, L["new"])):
        ax.axvline(x, color=TEXT_2, linewidth=1, linestyle=(0, (3, 3)))
        ax.text(x + 2, top * 0.92, label, fontsize=9, color=TEXT)
    beyond_label = L["beyond"].format(n=beyond) if lang == "en" else L["beyond"].format(n=fmt_int(beyond, lang))
    ax.text(178, top * 0.35, beyond_label, fontsize=9, color=TEXT_2, ha="right")
    ax.set_xlim(0, 180)
    ax.set_xticks(range(0, 181, 30))
    ax.set_title(L["age_title"], loc="left", fontsize=11, color=TEXT, pad=8)
    ax.set_xlabel(L["age_x"], color=TEXT_2, fontsize=9)
    ax.set_ylabel(L["age_y"], color=TEXT_2, fontsize=9)
    fig.tight_layout()
    fig.savefig(out / f"age-dernier-signal{'' if lang == 'fr' else '-en'}.png", facecolor="white")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lang", choices=("fr", "en"), default="fr")
    parser.add_argument("--out", default="docs")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    plt.rcParams["font.family"] = "DejaVu Sans"
    with psycopg.connect(get_settings().dsn) as conn:
        conn.execute("set timezone = 'Europe/Paris'")
        network(conn, args.lang, out)
        report_age(conn, args.lang, out)


if __name__ == "__main__":
    main()
