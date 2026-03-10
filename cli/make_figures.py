#!/usr/bin/env python3
"""
Generate plots from EPOCH-Bench results CSV.

Usage:
  python cli/make_figures.py
  python cli/make_figures.py --csv results/summary/_results.csv --outdir results/figs
  python cli/make_figures.py --json-dir results/raw   # enables phase radar
"""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

# ----------------------------
# HeyIntent brand palette (teal greens based on #194141)
# ----------------------------

BRAND_PRIMARY = "#194141"
# High-contrast palette: alternates dark/light across the green-teal spectrum
# so adjacent segments in stacked charts remain distinguishable.
BRAND_PALETTE = [
    "#194141",  # dark teal (brand)
    "#5CC29A",  # bright mint
    "#D4A017",  # golden yellow
    "#1A6B52",  # deep emerald
    "#F2C94C",  # bright yellow
    "#2E8B6A",  # medium green
    "#44B089",  # seafoam
    "#FFF4CC",  # pale yellow
]


def apply_brand_style() -> None:
    """Set matplotlib defaults to HeyIntent brand colors."""
    mpl.rcParams["axes.prop_cycle"] = mpl.cycler(color=BRAND_PALETTE)
    mpl.rcParams["axes.facecolor"] = "#FAFCFC"
    mpl.rcParams["figure.facecolor"] = "#FFFFFF"
    mpl.rcParams["axes.edgecolor"] = "#CCCCCC"
    mpl.rcParams["grid.color"] = "#D8E8E8"
    mpl.rcParams["text.color"] = "#1A1A1A"
    mpl.rcParams["axes.labelcolor"] = "#1A1A1A"
    mpl.rcParams["xtick.color"] = "#333333"
    mpl.rcParams["ytick.color"] = "#333333"


# ----------------------------
# Helpers
# ----------------------------

def ensure_outdir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def short_model(name: str) -> str:
    return name.split("/")[-1]


def infer_level(df: pd.DataFrame) -> pd.Series:
    """Return a Series with integer levels (1..6) if possible."""
    for col in ["level", "lvl", "level_id", "level_num"]:
        if col in df.columns:
            s = pd.to_numeric(df[col], errors="coerce")
            if s.notna().any():
                return s.astype("Int64")

    candidates = [c for c in ["problem", "task", "env", "scenario", "name"] if c in df.columns]
    if not candidates:
        candidates = [c for c in df.columns if df[c].dtype == "object"]

    level = pd.Series(pd.NA, index=df.index, dtype="Int64")
    patterns = [
        re.compile(r"level[_\-\s]?0?(\d{1,2})", re.IGNORECASE),
        re.compile(r"\bL0?(\d{1,2})\b", re.IGNORECASE),
    ]

    for col in candidates:
        col_vals = df[col].astype(str)
        extracted = pd.Series(pd.NA, index=df.index, dtype="Int64")
        for pat in patterns:
            m = col_vals.str.extract(pat)[0]
            m_num = pd.to_numeric(m, errors="coerce")
            extracted = extracted.fillna(m_num.astype("Int64"))
        level = level.fillna(extracted)
        if level.notna().mean() > 0.8:
            break

    return level


# ----------------------------
# Plots
# ----------------------------

def plot_sr_bar(df: pd.DataFrame, outpath: str, title: str) -> None:
    """Horizontal bar chart: Success Rate by model."""
    g = df.groupby("model")["solved"].mean().sort_values(ascending=True)
    sr_pct = g * 100.0

    plt.figure(figsize=(8.2, 5.4))
    plt.barh([short_model(m) for m in sr_pct.index], sr_pct.values, color=BRAND_PRIMARY)
    plt.xlabel("Success Rate (%)")
    plt.title(title)
    plt.grid(True, axis="x", alpha=0.3)
    plt.tight_layout()
    plt.savefig(outpath, dpi=220)
    plt.close()


def plot_stop_reasons_stacked(df: pd.DataFrame, outpath: str, title: str) -> None:
    """Stacked bar chart: stop reason distribution per model."""
    if "stop_reason" not in df.columns:
        print("  Warning: stop_reason column not found, skipping stop-reason plot.")
        return

    sr = df["stop_reason"].fillna("UNKNOWN").astype(str)

    counts = (
        df.assign(stop_reason=sr)
        .groupby(["model", "stop_reason"])
        .size()
        .unstack(fill_value=0)
    )

    pct = counts.div(counts.sum(axis=1), axis=0) * 100.0

    sr_by_model = df.groupby("model")["solved"].mean().sort_values(ascending=False)
    pct = pct.loc[sr_by_model.index]

    plt.figure(figsize=(10.0, 6.0))
    bottom = np.zeros(len(pct))
    x_labels = [short_model(m) for m in pct.index]
    x = np.arange(len(x_labels))

    colors = BRAND_PALETTE[:len(pct.columns)]
    for i, reason in enumerate(pct.columns):
        vals = pct[reason].to_numpy(dtype=float)
        plt.bar(x, vals, bottom=bottom, label=reason, color=colors[i % len(colors)])
        bottom += vals

    plt.xticks(x, x_labels, rotation=45, ha="right")
    plt.ylabel("Stop reason distribution (%)")
    plt.title(title)
    plt.grid(True, axis="y", alpha=0.25)
    plt.legend(fontsize=8, ncol=2)
    plt.tight_layout()
    plt.savefig(outpath, dpi=220)
    plt.close()


# ----------------------------
# Phase classification (from JSON step logs)
# ----------------------------

SETUP_ACTIONS = {"move", "switch-character", "pick-up"}
GOAL_ACTIONS = {"send-via-chronojohn", "receive-via-chronojohn",
                "unlock-with-key", "unlock", "unlock-vault",
                "pull-lever", "plant-tree"}


def _parse_action_name(action_str: str) -> str:
    return action_str.split("(")[0].strip().lower()


def classify_step(action_str: str, valid: bool, prev_valid: bool) -> Optional[str]:
    name = _parse_action_name(action_str)
    if name in ("done", "stuck"):
        return None
    if valid and not prev_valid:
        return "recovery"
    if name in GOAL_ACTIONS:
        return "execution"
    return "planning"


def load_phase_data(df: pd.DataFrame, json_dir: str) -> pd.DataFrame:
    """Enrich df with per-phase valid steps and tokens from JSON step logs."""
    phases = ["planning", "execution", "recovery"]
    for ph in phases:
        df[f"{ph}_valid"] = np.nan
        df[f"{ph}_tokens_out"] = np.nan

    json_path = Path(json_dir)
    matched = 0

    for idx, row in df.iterrows():
        safe_model = str(row["model"]).replace("/", "_").replace(":", "_")
        problem = str(row["problem"])

        pattern = f"{safe_model}_{problem}_*.json"
        candidates = sorted(json_path.glob(pattern))
        # Also search subdirectories (results/raw/<model>/)
        if not candidates:
            candidates = sorted(json_path.glob(f"**/{pattern}"))
        if not candidates:
            continue

        # Pick closest timestamp match
        row_ts = str(row.get("timestamp", ""))
        best = candidates[0]
        if row_ts and len(candidates) > 1:
            try:
                row_dt = datetime.fromisoformat(row_ts.replace("Z", "+00:00"))
                row_suffix = row_dt.strftime("%Y%m%d_%H%M%S")
                for c in candidates:
                    if row_suffix in c.stem:
                        best = c
                        break
            except (ValueError, AttributeError):
                pass

        try:
            with open(best, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue

        steps = data.get("steps", [])
        if not steps:
            continue

        phase_valid = {ph: 0 for ph in phases}
        phase_tokens = {ph: 0.0 for ph in phases}
        prev_valid = True

        for step in steps:
            action = step.get("action", "")
            s_valid = step.get("valid", False)
            ph = classify_step(action, s_valid, prev_valid)
            if ph is not None:
                if s_valid:
                    phase_valid[ph] += 1
                phase_tokens[ph] += step.get("tokens_out", 0) or 0
            prev_valid = s_valid

        for ph in phases:
            df.at[idx, f"{ph}_valid"] = phase_valid[ph]
            df.at[idx, f"{ph}_tokens_out"] = phase_tokens[ph]

        matched += 1

    print(f"  Phase enrichment: matched {matched}/{len(df)} runs")
    return df


def compute_esr_by_phase(df: pd.DataFrame) -> pd.DataFrame:
    """Compute ESR1k per phase (planning/execution/recovery) by model."""
    phases = ["planning", "execution", "recovery"]
    agg: dict = {"sr": ("solved", "mean")}
    for ph in phases:
        agg[f"{ph}_valid"] = (f"{ph}_valid", "sum")
        agg[f"{ph}_tokens"] = (f"{ph}_tokens_out", "sum")

    g = df.groupby("model").agg(**agg)
    g["SR_pct"] = g["sr"] * 100.0

    for ph in phases:
        g[f"ESR1k_{ph}"] = (
            g[f"{ph}_valid"] / g[f"{ph}_tokens"].replace(0, np.nan)
        ) * 1000.0

    return g


# ----------------------------
# Radar chart: Plan / Execute / Recover
# ----------------------------

def plot_esr_radar(g: pd.DataFrame, outpath: str, title: str) -> None:
    """
    Radar grid (small multiples): one mini-radar per model.
    3 axes: Planning / Execution / Recovery efficiency (ESR1k).
    SR (%) shown as text below each radar.
    """
    phase_cols = ["ESR1k_planning", "ESR1k_execution", "ESR1k_recovery"]
    labels = ["Planning", "Execution", "Recovery"]

    # Only keep models with data
    valid_mask = g[phase_cols].notna().all(axis=1)
    gg = g[valid_mask].sort_values("SR_pct", ascending=False)

    if gg.empty:
        print("  Warning: no phase data for radar chart, skipping.")
        return

    n_models = len(gg)
    ncols = min(4, n_models)
    nrows = (n_models + ncols - 1) // ncols

    # Normalize ESR values across all models for comparable radar shapes
    raw = gg[phase_cols].to_numpy(dtype=float)
    global_max = np.nanmax(raw, axis=0)
    global_max = np.where(global_max == 0, 1.0, global_max)
    normed = raw / global_max  # 0..1 per axis

    # Radar angles
    n_axes = len(labels)
    angles = np.linspace(0, 2 * np.pi, n_axes, endpoint=False).tolist()
    angles += angles[:1]  # close polygon

    fig, axes = plt.subplots(
        nrows, ncols,
        figsize=(3.4 * ncols, 3.6 * nrows),
        subplot_kw=dict(polar=True),
    )
    if nrows == 1 and ncols == 1:
        axes = np.array([[axes]])
    elif nrows == 1:
        axes = axes[np.newaxis, :]
    elif ncols == 1:
        axes = axes[:, np.newaxis]

    for i, (model, row) in enumerate(gg.iterrows()):
        r, c = divmod(i, ncols)
        ax = axes[r][c]

        vals = normed[i].tolist()
        vals += vals[:1]

        # Fill
        ax.fill(angles, vals, alpha=0.25, color=BRAND_PALETTE[0])
        ax.plot(angles, vals, linewidth=2, color=BRAND_PALETTE[0])

        # Dots at vertices
        ax.scatter(angles[:-1], vals[:-1], s=30, color=BRAND_PALETTE[0], zorder=5)

        # Raw ESR values at each vertex
        for j, (angle, v_norm, col) in enumerate(zip(angles[:-1], vals[:-1], phase_cols)):
            v_raw = row[col]
            ha = "center"
            offset = 0.18
            ax.text(angle, v_norm + offset, f"{v_raw:.1f}",
                    ha=ha, va="center", fontsize=7, fontweight="bold",
                    color=BRAND_PALETTE[0])

        # Axis labels
        ax.set_xticks(angles[:-1])
        ax.set_xticklabels(labels, fontsize=7.5)

        # Clean radial ticks
        ax.set_yticks([0.25, 0.5, 0.75, 1.0])
        ax.set_yticklabels(["", "", "", ""], fontsize=0)
        ax.set_ylim(0, 1.25)

        # Model name + SR
        sr = row["SR_pct"]
        model_short = short_model(model)
        ax.set_title(f"{model_short}\nSR {sr:.0f}%",
                     fontsize=9, fontweight="bold", pad=16)

    # Hide unused subplots
    for i in range(n_models, nrows * ncols):
        r, c = divmod(i, ncols)
        axes[r][c].set_visible(False)

    fig.suptitle(title, fontsize=13, fontweight="bold", y=1.02)
    fig.tight_layout()
    fig.savefig(outpath, dpi=220, bbox_inches="tight")
    plt.close(fig)
    print(f"  Saved radar: {outpath}")


def plot_esr_phase_grouped_bar(g: pd.DataFrame, outpath: str, title: str) -> None:
    """
    Grouped horizontal bar: Planning / Execution / Recovery ESR1k per model.
    SR (%) annotated on the right.
    """
    phase_cols = ["ESR1k_planning", "ESR1k_execution", "ESR1k_recovery"]
    phase_labels = {"ESR1k_planning": "Planning", "ESR1k_execution": "Execution",
                    "ESR1k_recovery": "Recovery"}
    phase_colors = [BRAND_PALETTE[0], BRAND_PALETTE[1], BRAND_PALETTE[2]]

    valid_mask = g[phase_cols].notna().any(axis=1)
    gg = g[valid_mask].sort_values("SR_pct", ascending=True)

    if gg.empty:
        print("  Warning: no phase data for grouped bar, skipping.")
        return

    model_labels = [short_model(m) for m in gg.index]
    y = np.arange(len(model_labels))
    n_bars = len(phase_cols)
    bar_h = 0.75 / n_bars

    fig, ax = plt.subplots(figsize=(9.5, max(4.5, 0.55 * len(model_labels))))

    for i, col in enumerate(phase_cols):
        vals = gg[col].fillna(0).to_numpy(dtype=float)
        ax.barh(y + i * bar_h - 0.375 + bar_h / 2, vals, height=bar_h,
                label=phase_labels[col], color=phase_colors[i])

    # SR annotation on right
    max_val = max(gg[c].fillna(0).max() for c in phase_cols)
    for i, (model, row) in enumerate(gg.iterrows()):
        sr = row["SR_pct"]
        ax.text(max_val * 1.03, y[i], f"SR {sr:.0f}%",
                va="center", fontsize=7.5, color="#666666", style="italic")

    ax.set_yticks(y)
    ax.set_yticklabels(model_labels)
    ax.set_xlabel("ESR₁ₖ (valid actions / 1k output tokens)")
    ax.set_title(title)
    ax.legend(fontsize=8, loc="lower right")
    ax.grid(True, axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(outpath, dpi=220, bbox_inches="tight")
    plt.close(fig)
    print(f"  Saved grouped bar: {outpath}")


# ----------------------------
# Option B — "SR vs Cost" bubble scatter
# X = tokens_out, Y = SR%, color = dominant stop reason, size = ESR1k
# ----------------------------

# Semantic stop-reason color map (intuitive: green=solved, red=stuck, etc.)
STOP_REASON_COLORS = {
    "SOLVED":              "#2E8B6A",  # green — success
    "TEMPORAL_DECAY":      "#85C1E9",  # pastel blue — ran out of steam
    "MAX_STEPS":           "#F2C94C",  # yellow — hit step limit
    "MAX_INVALID_STREAK":  "#C0392B",  # red — crashed hard
    "LOOP_DETECTED":       "#8E44AD",  # purple — going in circles
    "LLM_STUCK":           "#194141",  # dark teal — gave up
    "STAGNATION":          "#7F8C8D",  # grey — no progress
}


def _dominant_stop_reason(group: pd.DataFrame) -> str:
    """Return the most frequent stop reason for a model group."""
    if "stop_reason" not in group.columns:
        return "UNKNOWN"
    return group["stop_reason"].fillna("UNKNOWN").value_counts().index[0]


def plot_sr_vs_cost_bubble(df: pd.DataFrame, outpath: str, title: str) -> None:
    """
    Bubble scatter: who succeeds, at what cost, and how they fail.
    X = total tokens_out (cost proxy), Y = SR%, size = ESR1k, color = dominant stop reason.
    """
    g = df.groupby("model").agg(
        sr=("solved", "mean"),
        tokens_out=("tokens_out", "sum"),
        valid_steps=("world_valid_steps", "sum"),
        runs=("model", "size"),
    )
    g["SR_pct"] = g["sr"] * 100.0
    g["tokens_out_per_run"] = g["tokens_out"] / g["runs"]
    g["ESR1k"] = (g["valid_steps"] / g["tokens_out"].replace(0, np.nan)) * 1000.0

    # Dominant stop reason per model
    dom_reasons = df.groupby("model").apply(_dominant_stop_reason, include_groups=False)
    g["dominant_reason"] = dom_reasons

    fig, ax = plt.subplots(figsize=(10.5, 6.5))

    # Bubble sizes: scale ESR1k to visible dot area
    esr_vals = g["ESR1k"].fillna(0).to_numpy(dtype=float)
    size_min, size_max = 80, 800
    esr_range = esr_vals.max() - esr_vals.min() if esr_vals.max() != esr_vals.min() else 1.0
    sizes = size_min + (esr_vals - esr_vals.min()) / esr_range * (size_max - size_min)

    # Colors by dominant stop reason
    colors = [STOP_REASON_COLORS.get(r, "#999999") for r in g["dominant_reason"]]

    x = g["tokens_out_per_run"].to_numpy(dtype=float) / 1000.0  # in K tokens
    y = g["SR_pct"].to_numpy(dtype=float)

    ax.scatter(x, y, s=sizes, c=colors, alpha=0.75, edgecolors="white", linewidths=1.2, zorder=3)

    # Label each bubble
    for i, (model, row) in enumerate(g.iterrows()):
        label = short_model(model)
        esr = row["ESR1k"]
        ax.annotate(f"{label}\nESR {esr:.1f}",
                    (x[i], y[i]),
                    textcoords="offset points", xytext=(0, -int(np.sqrt(sizes[i])) - 6),
                    fontsize=6.5, ha="center", va="top", color="#333333")

    # Legend for stop reasons (only those present)
    seen = set(g["dominant_reason"])
    from matplotlib.lines import Line2D
    legend_handles = [Line2D([0], [0], marker="o", color="w", markerfacecolor=STOP_REASON_COLORS.get(r, "#999"),
                             markersize=9, label=r.replace("_", " ").title())
                      for r in ["SOLVED", "TEMPORAL_DECAY", "MAX_INVALID_STREAK",
                                "LOOP_DETECTED", "LLM_STUCK", "STAGNATION"]
                      if r in seen]
    ax.legend(handles=legend_handles, fontsize=7, title="Dominant failure", title_fontsize=8,
              loc="upper left", framealpha=0.9)

    ax.set_xlabel("Tokens out per run (K)")
    ax.set_ylabel("Success Rate (%)")
    ax.set_title(title)
    ax.grid(True, alpha=0.25)

    # Size legend (small annotation)
    ax.text(0.98, 0.02, "bubble size = ESR₁ₖ",
            transform=ax.transAxes, fontsize=7, ha="right", va="bottom",
            color="#888888", style="italic")

    fig.tight_layout()
    fig.savefig(outpath, dpi=220, bbox_inches="tight")
    plt.close(fig)
    print(f"  Saved bubble scatter: {outpath}")


# ----------------------------
# Option C — Pipeline fingerprint (stacked bar + SR label)
# ----------------------------

def plot_pipeline_fingerprint(df: pd.DataFrame, outpath: str, title: str) -> None:
    """
    Stacked bar per model: share of runs ending as SOLVED / TEMPORAL_DECAY /
    MAX_INVALID_STREAK / LOOP / STUCK / other.
    SR% annotated above each bar. Models sorted by SR descending.
    """
    if "stop_reason" not in df.columns:
        print("  Warning: stop_reason not found, skipping pipeline fingerprint.")
        return

    sr_col = df["stop_reason"].fillna("UNKNOWN").astype(str)

    # Canonical order for stop reasons (most positive -> most negative)
    canonical_order = ["SOLVED", "TEMPORAL_DECAY", "MAX_STEPS",
                       "MAX_INVALID_STREAK", "LOOP_DETECTED", "LLM_STUCK",
                       "STAGNATION"]

    counts = (
        df.assign(stop_reason=sr_col)
        .groupby(["model", "stop_reason"])
        .size()
        .unstack(fill_value=0)
    )
    pct = counts.div(counts.sum(axis=1), axis=0) * 100.0

    # Order columns canonically (put unknown/extra at end)
    ordered_cols = [c for c in canonical_order if c in pct.columns]
    extra_cols = [c for c in pct.columns if c not in canonical_order]
    pct = pct[ordered_cols + extra_cols]

    # Sort models by SR descending
    sr_by_model = df.groupby("model")["solved"].mean().sort_values(ascending=False)
    pct = pct.loc[sr_by_model.index]

    model_labels = [short_model(m) for m in pct.index]
    x = np.arange(len(model_labels))

    fig, ax = plt.subplots(figsize=(11.0, 5.5))
    bottom = np.zeros(len(pct))

    for reason in pct.columns:
        vals = pct[reason].to_numpy(dtype=float)
        color = STOP_REASON_COLORS.get(reason, "#AAAAAA")
        ax.bar(x, vals, bottom=bottom, label=reason.replace("_", " ").title(),
               color=color, edgecolor="white", linewidth=0.5)
        bottom += vals

    # SR% labels above bars
    for i, model in enumerate(pct.index):
        sr = sr_by_model[model] * 100.0
        ax.text(x[i], 103, f"{sr:.0f}%", ha="center", va="bottom",
                fontsize=8, fontweight="bold", color=BRAND_PRIMARY)

    ax.set_xticks(x)
    ax.set_xticklabels(model_labels, rotation=45, ha="right", fontsize=8)
    ax.set_ylabel("Run outcome distribution (%)")
    ax.set_ylim(0, 115)
    ax.set_title(title, pad=40)
    ax.grid(True, axis="y", alpha=0.2)

    # Secondary Y-axis: average total tokens per run (cost line)
    has_tokens = "tokens_out" in df.columns and "tokens_in" in df.columns
    if has_tokens:
        tok_mean = df.groupby("model").apply(
            lambda g: (g["tokens_in"].sum() + g["tokens_out"].sum()) / len(g),
            include_groups=False,
        )
        tok_vals = [tok_mean.get(m, 0) / 1000.0 for m in pct.index]  # in K

        ax2 = ax.twinx()
        ax2.plot(x, tok_vals, color="#555555", marker="D", markersize=5,
                 linewidth=1.8, linestyle="--", alpha=0.85, zorder=5,
                 label="Avg tokens/run")
        # Value labels on each point
        for i, v in enumerate(tok_vals):
            ax2.annotate(f"{v:.0f}K", (x[i], v),
                         textcoords="offset points", xytext=(0, 8),
                         fontsize=6.5, ha="center", color="#555555")
        ax2.set_ylabel("Avg total tokens / run (K)", color="#555555", fontsize=9)
        ax2.tick_params(axis="y", labelcolor="#555555", labelsize=8)
        ax2.spines["right"].set_color("#999999")
        # Merge legends above chart
        lines2, labels2 = ax2.get_legend_handles_labels()
        handles1, labels1 = ax.get_legend_handles_labels()
        ax.legend(handles1 + lines2, labels1 + labels2,
                  fontsize=7.5, ncol=4, loc="lower center",
                  bbox_to_anchor=(0.5, 1.02), framealpha=0.9)
    else:
        ax.legend(fontsize=7.5, ncol=4, loc="lower center",
                  bbox_to_anchor=(0.5, 1.02), framealpha=0.9)

    fig.tight_layout()
    fig.savefig(outpath, dpi=220, bbox_inches="tight")
    plt.close(fig)
    print(f"  Saved pipeline fingerprint: {outpath}")


# ----------------------------
# Tokens & Errors per model
# ----------------------------

def plot_tokens_and_errors(df: pd.DataFrame, outpath: str, title: str) -> None:
    """
    Dual-axis bar chart: total tokens (in+out+reasoning) on left axis,
    total errors (format + precondition + api) on right axis, per model.
    Models sorted by SR descending.
    """
    # Aggregate per model
    g = df.groupby("model").agg(
        sr=("solved", "mean"),
        tokens_in=("tokens_in", "mean"),
        tokens_out=("tokens_out", "mean"),
        tokens_reasoning=("tokens_reasoning", "mean"),
        format_errors=("format_errors", "mean"),
        precondition_errors=("precondition_errors", "mean"),
        api_errors=("api_errors", "mean"),
    )
    g["tokens_total"] = g["tokens_in"].fillna(0) + g["tokens_out"].fillna(0) + g["tokens_reasoning"].fillna(0)
    g["errors_total"] = g["format_errors"].fillna(0) + g["precondition_errors"].fillna(0) + g["api_errors"].fillna(0)
    g = g.sort_values("sr", ascending=True)

    model_labels = [short_model(m) for m in g.index]
    y = np.arange(len(model_labels))
    bar_h = 0.35

    fig, ax1 = plt.subplots(figsize=(10.0, max(5.0, 0.55 * len(model_labels))))

    # Tokens bars (left axis)
    bars_tok = ax1.barh(y + bar_h / 2, g["tokens_total"].to_numpy(dtype=float) / 1000.0,
                        height=bar_h, color=BRAND_PALETTE[0], label="Avg tokens / run (K)", zorder=3)
    ax1.set_xlabel("Avg tokens / run (K)", color=BRAND_PALETTE[0])
    ax1.tick_params(axis="x", labelcolor=BRAND_PALETTE[0])

    # Errors bars (right axis)
    ax2 = ax1.twiny()
    bars_err = ax2.barh(y - bar_h / 2, g["errors_total"].to_numpy(dtype=float),
                        height=bar_h, color=BRAND_PALETTE[2], label="Avg errors / run", zorder=3)
    ax2.set_xlabel("Avg errors / run", color=BRAND_PALETTE[2])
    ax2.tick_params(axis="x", labelcolor=BRAND_PALETTE[2])

    # Value labels on bars
    for i, (tok, err) in enumerate(zip(g["tokens_total"], g["errors_total"])):
        ax1.text(tok / 1000.0 + 0.5, y[i] + bar_h / 2, f"{tok / 1000.0:.0f}K",
                 va="center", fontsize=7, color=BRAND_PALETTE[0], fontweight="bold")
        ax2.text(err + 0.15, y[i] - bar_h / 2, f"{err:.1f}",
                 va="center", fontsize=7, color=BRAND_PALETTE[2], fontweight="bold")

    ax1.set_yticks(y)
    ax1.set_yticklabels(model_labels)
    ax1.set_title(title, pad=30)
    ax1.grid(True, axis="x", alpha=0.2)

    # Combined legend
    from matplotlib.patches import Patch
    legend_elements = [
        Patch(facecolor=BRAND_PALETTE[0], label="Avg tokens / run (K)"),
        Patch(facecolor=BRAND_PALETTE[2], label="Avg errors / run"),
    ]
    ax1.legend(handles=legend_elements, fontsize=8, loc="lower right")

    fig.tight_layout()
    fig.savefig(outpath, dpi=220, bbox_inches="tight")
    plt.close(fig)
    print(f"  Saved tokens & errors chart: {outpath}")


# ----------------------------
# Main
# ----------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description="Generate EPOCH-Bench plots.")
    ap.add_argument("--csv", default="results/summary/_results.csv",
                    help="Path to results CSV (default: results/summary/_results.csv)")
    ap.add_argument("--outdir", default="results/figs",
                    help="Output directory for figures (default: results/figs)")
    ap.add_argument("--json-dir", default=None,
                    help="Directory with JSON step logs (enables phase ESR radar)")
    args = ap.parse_args()

    apply_brand_style()

    outdir = ensure_outdir(args.outdir)
    df = pd.read_csv(args.csv)

    required = {"model", "solved"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV missing required columns: {sorted(missing)}")

    # Normalize valid_steps column name
    if "valid_steps" not in df.columns and "world_valid_steps" in df.columns:
        df["valid_steps"] = df["world_valid_steps"]

    df["level"] = infer_level(df)

    # SR bar (all levels)
    print("Generating SR bar chart (overall)...")
    plot_sr_bar(df, os.path.join(outdir, "fig_sr_overall.png"),
                title="Success Rate by Model (All Levels)")

    # Option B — SR vs Cost bubble scatter (overall)
    if "tokens_out" in df.columns:
        print("Generating SR vs Cost bubble scatter (overall)...")
        plot_sr_vs_cost_bubble(df, os.path.join(outdir, "fig_sr_vs_cost_overall.png"),
                               title="SR vs Token Cost — Who Succeeds, at What Price, and How They Fail")

    # Option C — Pipeline fingerprint (overall)
    print("Generating pipeline fingerprint (overall)...")
    plot_pipeline_fingerprint(df, os.path.join(outdir, "fig_pipeline_fingerprint_overall.png"),
                              title="Pipeline Fingerprint — Run Outcome Distribution (All Levels)")

    # Tokens & Errors per model
    tok_err_cols = {"tokens_in", "tokens_out", "format_errors", "precondition_errors"}
    if tok_err_cols.issubset(set(df.columns)):
        print("Generating tokens & errors chart (overall)...")
        plot_tokens_and_errors(df, os.path.join(outdir, "fig_tokens_errors_overall.png"),
                               title="Tokens & Errors per Model (Avg per Run, All Levels)")

    # Stop reasons (hardest level)
    if df["level"].notna().any():
        levels_present = sorted([int(x) for x in df["level"].dropna().unique()])
        target = 6 if 6 in levels_present else max(levels_present)
        df_l = df[df["level"] == target].copy()
        tag = f"L{target:02d}"

        print(f"Generating stop-reason chart ({tag})...")
        plot_stop_reasons_stacked(df_l, os.path.join(outdir, f"fig_stop_reasons_{tag.lower()}.png"),
                                  title=f"Stop-Reason Distribution ({tag})")

        # Option B + C for hardest level too
        if "tokens_out" in df_l.columns:
            print(f"Generating SR vs Cost bubble ({tag})...")
            plot_sr_vs_cost_bubble(df_l, os.path.join(outdir, f"fig_sr_vs_cost_{tag.lower()}.png"),
                                   title=f"SR vs Token Cost ({tag})")
        print(f"Generating pipeline fingerprint ({tag})...")
        plot_pipeline_fingerprint(df_l, os.path.join(outdir, f"fig_pipeline_fingerprint_{tag.lower()}.png"),
                                  title=f"Pipeline Fingerprint — Run Outcomes ({tag})")

    # Phase ESR radar (requires --json-dir)
    if args.json_dir:
        print("Loading JSON phase data...")
        df_enriched = load_phase_data(df.copy(), args.json_dir)
        has_phase = df_enriched["execution_tokens_out"].notna().any()

        if has_phase:
            esr_phases = compute_esr_by_phase(df_enriched)

            print("Generating ESR phase radar (overall)...")
            plot_esr_radar(esr_phases, os.path.join(outdir, "fig_esr_radar_overall.png"),
                           title="ESR₁ₖ Phase Radar — Plan / Execute / Recover (All Levels)")

            plot_esr_phase_grouped_bar(esr_phases, os.path.join(outdir, "fig_esr_phases_bar_overall.png"),
                                       title="ESR₁ₖ by Phase — Plan / Execute / Recover (All Levels)")

            # Level-specific radar
            if df["level"].notna().any():
                df_l_enriched = load_phase_data(df_l.copy(), args.json_dir)
                if df_l_enriched["execution_tokens_out"].notna().any():
                    esr_l = compute_esr_by_phase(df_l_enriched)
                    print(f"Generating ESR phase radar ({tag})...")
                    plot_esr_radar(esr_l, os.path.join(outdir, f"fig_esr_radar_{tag.lower()}.png"),
                                   title=f"ESR₁ₖ Phase Radar — Plan / Execute / Recover ({tag})")
                    plot_esr_phase_grouped_bar(esr_l, os.path.join(outdir, f"fig_esr_phases_bar_{tag.lower()}.png"),
                                               title=f"ESR₁ₖ by Phase — Plan / Execute / Recover ({tag})")
        else:
            print("  Warning: no JSON files matched, skipping phase radar.")

    print(f"Done. Outputs written to: {outdir}")


if __name__ == "__main__":
    main()
