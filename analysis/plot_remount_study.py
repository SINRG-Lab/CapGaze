#!/usr/bin/env python3
"""Plot remount study results."""

import argparse
import csv
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
from paper_style import SERIF
import numpy as np


mpl.rcParams["font.family"]      = SERIF
mpl.rcParams["mathtext.fontset"] = "stix"
mpl.rcParams["axes.linewidth"]   = 2.6


_RUN_COLORS = ["#3498db", "#e74c3c", "#e67e22", "#9b59b6", "#16a085", "#2c3e50"]

_DRIFT_COLORS = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#17becf"]

SENSOR_NAMES = ["SC", "AC1", "AC2", "AC3", "AC4"]

PAPER_FIG6 = dict(
    figsize=(11.08, 7.72),
    adjust=dict(left=0.1532, right=0.9902, top=0.9855, bottom=0.0837, hspace=0.0665),
    tick_size=33, label_size=36, legend_size=22,
    top_major=200, bottom_major=2,
)


def load_runs(csv_file):
    """Load angular errors for each run."""
    runs = {}
    with open(csv_file, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            run = int(row["run_idx"])
            ang = float(row["ang_error_deg"])
            runs.setdefault(run, []).append(ang)
    return runs


def load_sensor_table(csv_file):
    """Load sensor readings grouped by run and target."""
    by_run = {}
    n_sens = None
    with open(csv_file, newline="") as f:
        reader = csv.DictReader(f)
        sensor_cols = [c for c in reader.fieldnames if c.startswith("sensor_")]
        if not sensor_cols:
            return 0, {}
        n_sens = len(sensor_cols)
        for row in reader:
            run = int(row["run_idx"])
            vals = [float(row[c]) for c in sensor_cols]
            by_run.setdefault(run, []).append(vals)
    by_run = {k: np.array(v) for k, v in by_run.items()}
    return n_sens, by_run


def plot_sensor_drift(csv_file, save_path=None, only_runs=None, paper=False):
    """Plot baseline shifts and scale ratios for each sensor."""
    if paper:
        with mpl.rc_context({"axes.linewidth": 0.8}):
            return _plot_sensor_drift(csv_file, save_path, only_runs, PAPER_FIG6)
    return _plot_sensor_drift(csv_file, save_path, only_runs, None)


def _plot_sensor_drift(csv_file, save_path, only_runs, spec):
    n_sens, by_run = load_sensor_table(csv_file)
    if n_sens == 0 or 0 not in by_run or len(by_run) < 2:
        print("Need a baseline run + at least one remount run to plot drift.")
        return
    sorted_runs = sorted(by_run.keys())
    if only_runs is not None:
        only_set = {0} | set(only_runs)
        sorted_runs = [r for r in sorted_runs if r in only_set]
        if len(sorted_runs) < 2:
            print(f"Filter --runs left no remount to compare against baseline.")
            return
    base = by_run[0]
    base_mean = base.mean(axis=0)
    base_std  = base.std(axis=0)
    base_std_safe = np.where(base_std > 1e-3, base_std, 1.0)

    FONT_SIZE  = spec["tick_size"] if spec else 28
    LABEL_SIZE = spec["label_size"] if spec else 34

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=spec["figsize"] if spec else (14, 10),
                                   sharex=True)

    sensor_x = np.arange(n_sens)
    selected_remounts = [r for r in sorted_runs if r != 0]
    n_remounts = len(selected_remounts)
    bar_width = 0.8 / max(n_remounts, 1)

    print(f"Sensor drift across runs — {csv_file}")
    print(f"  baseline μ : {[f'{v:.1f}' for v in base_mean]}")
    print(f"  baseline σ : {[f'{v:.1f}' for v in base_std]}\n")

    for idx, run in enumerate(selected_remounts):
        arr = by_run[run]
        d_mu  = arr.mean(axis=0) - base_mean
        ratio = arr.std(axis=0)  / base_std_safe
        offset = (idx - (n_remounts - 1) / 2) * bar_width
        color = _DRIFT_COLORS[idx % len(_DRIFT_COLORS)]
        ax1.bar(sensor_x + offset, d_mu, width=bar_width, color=color,
                edgecolor="black", linewidth=1.0, label=f"remount {run}")
        ax2.bar(sensor_x + offset, ratio, width=bar_width, color=color,
                edgecolor="black", linewidth=1.0, label=f"remount {run}")
        print(f"  remount {run}:")
        print(f"    Δμ     = {[f'{v:+.1f}' for v in d_mu]}")
        print(f"    σ ratio= {[f'{v:.2f}' for v in ratio]}")

    names = SENSOR_NAMES if n_sens == len(SENSOR_NAMES) else [f"S{i}" for i in range(n_sens)]

    if spec:
        ax1.axhline(0, color="black", linewidth=0.8)
        ax2.axhline(1.0, color="black", linewidth=1.0, linestyle="--")
        for ax, step in ((ax1, spec["top_major"]), (ax2, spec["bottom_major"])):
            ax.yaxis.set_major_locator(mpl.ticker.MultipleLocator(step))
            ax.tick_params(axis="both", which="major", labelsize=FONT_SIZE)
            ax.grid(which="major", axis="y", linestyle=":", alpha=0.5)
        ax1.set_ylabel("Baseline change", fontsize=LABEL_SIZE)
        ax2.set_ylabel("Peak ratio", fontsize=LABEL_SIZE)
        ax2.set_xticks(sensor_x)
        ax2.set_xticklabels(names)
        ax1.legend(fontsize=spec["legend_size"], loc="lower left")
        fig.subplots_adjust(**spec["adjust"])
    else:
        ax1.axhline(0, color="black", linewidth=1.5, linestyle="-", alpha=0.7)
        ax1.set_ylabel("Baseline change", fontsize=LABEL_SIZE)
        ax1.tick_params(axis="both", which="major",
                        labelsize=FONT_SIZE, width=2.2, length=9, pad=6)
        ax1.grid(which="major", axis="y", linestyle="--", linewidth=0.8, alpha=0.7)
        for spine in ax1.spines.values():
            spine.set_linewidth(2.6)
        ax1.legend(fontsize=FONT_SIZE - 6, loc="best")

        ax2.axhline(1.0, color="black", linewidth=1.5, linestyle="--", alpha=0.7)
        ax2.set_ylabel("Peak ratio", fontsize=LABEL_SIZE)
        ax2.set_xlabel("Sensor", fontsize=LABEL_SIZE)
        ax2.set_xticks(sensor_x)
        ax2.set_xticklabels(names)
        ax2.tick_params(axis="both", which="major",
                        labelsize=FONT_SIZE, width=2.2, length=9, pad=6)
        ax2.grid(which="major", axis="y", linestyle="--", linewidth=0.8, alpha=0.7)
        for spine in ax2.spines.values():
            spine.set_linewidth(2.6)
        plt.tight_layout()

    if save_path:
        fig.savefig(save_path, dpi=300 if spec else 150, bbox_inches="tight")
        print(f"Saved to {save_path}")
    if save_path:
        plt.close(fig)
    else:
        plt.show()


def plot_remount_cdf(csv_file, save_path=None, xmax=None, only_runs=None):
    """Plot cumulative angular errors for each run."""
    runs = load_runs(csv_file)
    if not runs:
        print("No data found in", csv_file)
        return
    sorted_runs = sorted(runs.keys())
    if only_runs is not None:
        only_set = set(only_runs)
        sorted_runs = [r for r in sorted_runs if r in only_set]
        if not sorted_runs:
            print(f"Filter --runs left no runs in {csv_file}.")
            return

    FONT_SIZE  = 28
    LABEL_SIZE = 34

    fig, ax = plt.subplots(figsize=(14, 6))

    all_errs = np.concatenate([np.asarray(runs[r]) for r in sorted_runs])
    if xmax is None:
        xmax = float(np.percentile(all_errs, 99))

    print(f"Remount study — {csv_file}")
    print(f"{'run':>10}  {'n':>4}  {'mean':>7}  {'median':>7}  {'p90':>7}")
    for run in sorted_runs:
        errs = np.asarray(runs[run])
        mask = errs <= xmax
        used = errs[mask]
        if len(used) < 2:
            print(f"  run {run}: too few samples to plot")
            continue
        sorted_e = np.sort(used)
        cdf = np.arange(1, len(sorted_e) + 1) / len(sorted_e)
        label = "baseline" if run == 0 else f"remount {run}"
        color = _RUN_COLORS[run % len(_RUN_COLORS)]
        ax.plot(sorted_e, cdf, color=color, linewidth=5.0, label=label, zorder=3)
        print(f"  {label:>10}  {len(errs):>4}  "
              f"{errs.mean():>5.2f}°  {np.median(errs):>5.2f}°  "
              f"{np.percentile(errs, 90):>5.2f}°")

    ax.set_xlim(0, xmax)
    ax.set_ylim(0, 1.0)
    ax.set_xlabel(r"Angular gaze error ($^\circ$)", fontsize=LABEL_SIZE)
    ax.set_ylabel("CDF", fontsize=LABEL_SIZE)
    ax.tick_params(axis="both", which="major",
                   labelsize=FONT_SIZE, width=2.2, length=9, pad=6)
    ax.tick_params(axis="both", which="minor", width=1.4, length=5)
    ax.grid(which="major", linestyle="--", linewidth=0.8, alpha=0.7)
    ax.grid(which="minor", linestyle="--", linewidth=0.2, alpha=0.5)
    ax.minorticks_on()
    for spine in ax.spines.values():
        spine.set_linewidth(2.6)
    ax.legend(fontsize=FONT_SIZE - 4, loc="lower right")

    plt.tight_layout()
    if save_path:
        fig.savefig(save_path, dpi=150, bbox_inches="tight")
        print(f"Saved to {save_path}")
    if save_path:
        plt.close(fig)
    else:
        plt.show()


def main():
    parser = argparse.ArgumentParser(
        description="Plots from a remount_study_*.csv: angular-error CDF "
                    "and per-sensor drift (baseline shift + scale ratio)."
    )
    parser.add_argument("csv_file", help="remount_study_*.csv from controller_adp")
    parser.add_argument("--save", default=None,
                        help="Save the angular-error CDF figure to this path")
    parser.add_argument("--save-sensors", default=None,
                        help="Save the per-sensor drift figure (Δμ + σ ratio)")
    parser.add_argument("--xmax", type=float, default=None,
                        help="Upper x-axis limit in degrees (default: 99th percentile)")
    parser.add_argument("--cdf-only", action="store_true",
                        help="Skip the sensor-drift figure")
    parser.add_argument("--sensors-only", action="store_true",
                        help="Skip the angular-error CDF figure")
    parser.add_argument("--runs", type=int, nargs="+", default=None,
                        help="Subset of run indices to plot, e.g. '--runs 0 2' "
                             "for baseline + remount 2 only. Default: all runs.")
    parser.add_argument("--paper", action="store_true",
                        help="Draw the sensor-drift figure as Figure 6 of the paper")
    args = parser.parse_args()

    if not args.sensors_only:
        plot_remount_cdf(args.csv_file, save_path=args.save, xmax=args.xmax,
                         only_runs=args.runs)
    if not args.cdf_only:
        plot_sensor_drift(args.csv_file, save_path=args.save_sensors,
                          only_runs=args.runs, paper=args.paper)


if __name__ == "__main__":
    main()