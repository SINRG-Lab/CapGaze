#!/usr/bin/env python3
"""Plot sensor readings before and after remounting."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
from paper_style import SERIF
import numpy as np


mpl.rcParams["font.family"]      = SERIF
mpl.rcParams["mathtext.fontset"] = "stix"
mpl.rcParams["axes.linewidth"]   = 2.6


SENSOR_COLORS = ["black", "red", "#3498db", "#f39c12", "#2ecc71", "#9b59b6"]


PANEL_ORDER  = ["premount", "during_pass1", "after_pass1", "after_pass2"]
PANEL_LABELS = {"premount":     "Pre-mount",
                "during_pass1": "During Pass 1",
                "after_pass1":  "After Pass 1",
                "after_pass2":  "After Pass 2"}


def load_session(csv_path):
    """Load sensor readings grouped by phase."""
    by_phase = defaultdict(lambda: {"t": [], "raw": [], "corr": []})
    sensor_ids = None

    with open(csv_path, newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        if fields is None:
            raise ValueError(f"{csv_path}: empty CSV")
        sensor_cols = [c for c in fields if c.startswith("sensor_")]
        corr_cols   = [c for c in fields if c.startswith("corrected_")]
        if not sensor_cols or len(sensor_cols) != len(corr_cols):
            raise ValueError(f"{csv_path}: expected matched sensor_* and "
                             f"corrected_* columns")
        sensor_ids = [int(c.split("_", 1)[1]) for c in sensor_cols]

        for row in reader:
            phase = row["phase"]
            by_phase[phase]["t"].append(float(row["time"]))
            by_phase[phase]["raw"].append([float(row[c]) for c in sensor_cols])
            by_phase[phase]["corr"].append([float(row[c]) for c in corr_cols])

    out = {}
    for phase, blocks in by_phase.items():
        out[phase] = {
            "t":    np.asarray(blocks["t"], dtype=float),
            "raw":  np.asarray(blocks["raw"], dtype=float),
            "corr": np.asarray(blocks["corr"], dtype=float),
            "sensor_ids": sensor_ids,
        }
    return out


def load_meta(csv_path):
    """Load calibration parameters from the metadata file."""
    meta_path = Path(str(csv_path).replace(".csv", "_meta.json"))
    if meta_path.exists():
        with open(meta_path) as f:
            meta = json.load(f)
        return meta
    return None


def plot_session(csv_path, save_path=None,
                 xmax_pre=None,
                 xmax_during=None, xmax_after1=None, xmax_after2=None,
                 show_corrected=True, linewidth=4.0,
                 select_sensors=None):
    data = load_session(csv_path)
    for phase in ("premount", "pass1", "pass2"):
        if phase not in data:
            raise ValueError(f"{csv_path}: phase '{phase}' missing")

    all_sensor_ids = data["premount"]["sensor_ids"]
    if select_sensors is not None:
        missing = [s for s in select_sensors if s not in all_sensor_ids]
        if missing:
            raise ValueError(f"{csv_path}: requested sensors {missing} not "
                             f"in CSV (available: {all_sensor_ids})")
        keep_idx = [all_sensor_ids.index(s) for s in select_sensors]
        sensor_ids = list(select_sensors)
        for phase in data:
            data[phase]["raw"]  = data[phase]["raw"][:, keep_idx]
            data[phase]["corr"] = data[phase]["corr"][:, keep_idx]
    else:
        keep_idx = list(range(len(all_sensor_ids)))
        sensor_ids = all_sensor_ids
    n_active = len(sensor_ids)

    mu_pre = data["premount"]["raw"].mean(axis=0)

    meta = load_meta(csv_path)
    if meta is not None:
        a1 = np.asarray(meta["pass1"]["a"], dtype=float)[keep_idx]
        b1 = np.asarray(meta["pass1"]["b"], dtype=float)[keep_idx]
        a2 = np.asarray(meta["pass2"]["a"], dtype=float)[keep_idx]
        b2 = np.asarray(meta["pass2"]["b"], dtype=float)[keep_idx]
    else:
        def _recover(phase):
            r = data[phase]["raw"]; c = data[phase]["corr"]
            if len(r) < 2:
                return np.ones(n_active), mu_pre.copy()
            ds = r[-1] - r[0]
            dc = c[-1] - c[0]
            a = np.where(np.abs(ds) > 1e-6, dc / np.where(ds == 0, 1, ds), 1.0)
            b = r[0] - np.where(np.abs(a) > 1e-6, c[0] / np.where(a == 0, 1, a), 0.0)
            return a, b
        a1, b1 = _recover("pass1")
        a2, b2 = _recover("pass2")

    pre_t   = data["premount"]["t"]
    pre_raw = data["premount"]["raw"]
    p1_t    = data["pass1"]["t"]
    p1_raw  = data["pass1"]["raw"]
    p2_t    = data["pass2"]["t"]
    p2_raw  = data["pass2"]["raw"]

    has_after = "after_pass2" in data and len(data["after_pass2"]["t"]) > 0
    if has_after:
        ap2_t   = data["after_pass2"]["t"]
        ap2_raw = data["after_pass2"]["raw"]
    else:
        print(f"  ⚠ CSV has no 'after_pass2' phase — falling back to the "
              f"tail of the Pass-2 buffer for the 'After Pass 2' panel.")
        ap2_t   = p2_t
        ap2_raw = p2_raw

    def _apply(raw, a, b):
        return a * (raw - b)

    panels = {
        "premount": {
            "t":    pre_t,
            "raw":  pre_raw - mu_pre,
            "corr": None,
            "xmax": xmax_pre if xmax_pre is not None else
                    (pre_t[-1] if len(pre_t) else 1.0),
        },
        "during_pass1": {
            "t":    p1_t,
            "raw":  p1_raw - mu_pre,         # shifted, uncorrected
            "corr": None,                    # NO correction shown
            "xmax": xmax_during if xmax_during is not None else
                    (p1_t[-1] if len(p1_t) else 1.0),
        },
        "after_pass1": {
            "t":    p2_t,
            "raw":  p2_raw - mu_pre,         # the full 10 s buffer…
            "corr": _apply(p2_raw, a1, b1),  # …with Pass-1 (a, b) active
            "xmax": xmax_after1 if xmax_after1 is not None else
                    (p2_t[-1] if len(p2_t) else 1.0),
        },
        "after_pass2": {
            "t":    ap2_t,
            "raw":  ap2_raw - mu_pre,
            "corr": _apply(ap2_raw, a2, b2),
            "xmax": xmax_after2 if xmax_after2 is not None else
                    (ap2_t[-1] if len(ap2_t) else 1.0),
        },
    }

    FONT_SIZE   = 52
    LABEL_SIZE  = 64
    TITLE_SIZE  = 60
    LEGEND_SIZE = 42

    all_values = []
    for key in PANEL_ORDER:
        p = panels[key]
        if p["raw"].size:
            all_values.append(p["raw"])
        if p["corr"] is not None and p["corr"].size:
            all_values.append(p["corr"])
    flat = np.concatenate([v.ravel() for v in all_values]) if all_values \
           else np.array([0.0, 1.0])
    y_lo = float(np.min(flat))
    y_hi = float(np.max(flat))
    y_pad = 0.06 * (y_hi - y_lo if y_hi > y_lo else 1.0)
    y_range = (y_lo - y_pad, y_hi + y_pad)

    sensor_handles_holder = []

    def _draw_panel(ax, key, show_y_label, show_x_label=True):
        panel = panels[key]
        t    = panel["t"]
        raw  = panel["raw"]
        corr = panel["corr"]

        ax.axhline(0, color="black", linewidth=1.5, linestyle="-",
                   alpha=0.5, zorder=1)

        for s_idx in range(n_active):
            color = SENSOR_COLORS[s_idx % len(SENSOR_COLORS)]
            sid = sensor_ids[s_idx]
            if corr is None:
                h, = ax.plot(t, raw[:, s_idx], color=color,
                             linewidth=linewidth, alpha=0.95,
                             label=f"S{sid}", zorder=3)
                if key == "premount" and len(sensor_handles_holder) < n_active:
                    sensor_handles_holder.append(h)
            else:
                ax.plot(t, raw[:, s_idx], color=color,
                        linewidth=linewidth * 0.9, alpha=0.55,
                        linestyle="--", zorder=2)
                if show_corrected:
                    ax.plot(t, corr[:, s_idx], color=color,
                            linewidth=linewidth, alpha=0.95,
                            linestyle="-", zorder=3)

        ax.set_xlim(0, panel["xmax"])
        ax.set_ylim(*y_range)
        ax.set_title(PANEL_LABELS[key], fontsize=TITLE_SIZE, pad=12)
        if show_x_label:
            ax.set_xlabel("Time (s)", fontsize=LABEL_SIZE)
        if show_y_label:
            ax.set_ylabel("c_P", fontsize=LABEL_SIZE)
        ax.tick_params(axis="both", which="major",
                       labelsize=FONT_SIZE, width=2.2, length=9, pad=6)
        ax.tick_params(axis="both", which="minor", width=1.4, length=5)
        ax.grid(which="major", linestyle="--", linewidth=0.8, alpha=0.7)
        ax.grid(which="minor", linestyle="--", linewidth=0.2, alpha=0.5)
        ax.minorticks_on()
        for spine in ax.spines.values():
            spine.set_linewidth(2.6)

    fig_pre, ax_pre = plt.subplots(1, 1, figsize=(18, 7))
    _draw_panel(ax_pre, "premount", show_y_label=True)
    ax_pre.set_title("")
    fig_pre.tight_layout()

    p1_window = panels["after_pass1"]
    p2_window = panels["after_pass2"]
    p1_t_seg   = p1_window["t"]
    p1_raw_seg = p1_window["raw"]
    p1_corr_seg = p1_window["corr"]
    t_split = (p1_t_seg[-1] if len(p1_t_seg) else 0.0)
    p2_t_seg = p2_window["t"] + t_split
    p2_raw_seg = p2_window["raw"]
    p2_corr_seg = p2_window["corr"]
    t_end = (p2_t_seg[-1] if len(p2_t_seg) else t_split)

    fig_post, ax_post = plt.subplots(1, 1, figsize=(18, 7))
    ax_post.axhline(0, color="black", linewidth=1.5, linestyle="-",
                    alpha=0.5, zorder=1)
    if t_split > 0:
        ax_post.axvline(t_split, color="#555555", linewidth=2.0,
                        linestyle=":", alpha=0.7, zorder=2)
    raw_t_all   = np.concatenate([p1_t_seg, p2_t_seg]) if len(p2_t_seg) else p1_t_seg
    raw_all     = (np.concatenate([p1_raw_seg, p2_raw_seg], axis=0)
                   if len(p2_t_seg) else p1_raw_seg)
    for s_idx in range(n_active):
        color = SENSOR_COLORS[s_idx % len(SENSOR_COLORS)]
        ax_post.plot(raw_t_all, raw_all[:, s_idx], color=color,
                     linewidth=linewidth * 0.9, alpha=0.55,
                     linestyle="--", zorder=2)
        if show_corrected:
            ax_post.plot(p1_t_seg, p1_corr_seg[:, s_idx], color=color,
                         linewidth=linewidth, alpha=0.95,
                         linestyle="-", zorder=3)
            ax_post.plot(p2_t_seg, p2_corr_seg[:, s_idx], color=color,
                         linewidth=linewidth, alpha=0.95,
                         linestyle="-", zorder=3)
    ax_post.set_xlim(0, t_end)
    ax_post.set_ylim(*y_range)
    ax_post.set_xlabel("Time (s)", fontsize=LABEL_SIZE)
    ax_post.set_ylabel("c_P", fontsize=LABEL_SIZE)
    ax_post.tick_params(axis="both", which="major",
                        labelsize=FONT_SIZE, width=2.2, length=9, pad=6)
    ax_post.tick_params(axis="both", which="minor", width=1.4, length=5)
    ax_post.grid(which="major", linestyle="--", linewidth=0.8, alpha=0.7)
    ax_post.grid(which="minor", linestyle="--", linewidth=0.2, alpha=0.5)
    ax_post.minorticks_on()
    for spine in ax_post.spines.values():
        spine.set_linewidth(2.6)

    from matplotlib.lines import Line2D
    style_handles = [
        Line2D([0], [0], color="black", linewidth=linewidth,
               linestyle="-", label="Corrected"),
        Line2D([0], [0], color="black", linewidth=linewidth * 0.9,
               linestyle="--", alpha=0.6, label="Raw"),
    ]
    leg_style = ax_post.legend(handles=style_handles,
                               loc="upper right",
                               fontsize=LEGEND_SIZE,
                               frameon=True, framealpha=0.95,
                               edgecolor="black", borderpad=0.5,
                               handlelength=2.6, handletextpad=0.6)
    leg_style.get_frame().set_linewidth(2.0)
    fig_post.tight_layout()

    print(f"Remount session — {csv_path}")
    print(f"  μ⁰ (pre-mount mean) : {[f'{v:.1f}' for v in mu_pre]}")
    print(f"  a₁ (Pass-1 gain)    : {[f'{v:.3f}' for v in a1]}")
    print(f"  b₁ (Pass-1 offset)  : {[f'{v:.1f}' for v in b1]}")
    print(f"  a₂ (Pass-2 gain)    : {[f'{v:.3f}' for v in a2]}")
    print(f"  b₂ (Pass-2 offset)  : {[f'{v:.1f}' for v in b2]}")
    for key in PANEL_ORDER:
        panel = panels[key]
        raw = panel["raw"]
        corr = panel["corr"]
        if raw.size == 0:
            continue
        print(f"  {PANEL_LABELS[key]}: n={len(raw)}")
        print(f"     raw  − μ⁰ mean = {[f'{v:.1f}' for v in raw.mean(axis=0)]}")
        print(f"     raw  − μ⁰ std  = {[f'{v:.1f}' for v in raw.std(axis=0)]}")
        if corr is not None:
            print(f"     corr mean      = {[f'{v:.1f}' for v in corr.mean(axis=0)]}")
            print(f"     corr std       = {[f'{v:.1f}' for v in corr.std(axis=0)]}")

    if save_path:
        base = Path(save_path)
        stem = base.with_suffix("")
        ext  = base.suffix or ".png"
        pre_path  = stem.with_name(stem.name + "_premount").with_suffix(ext)
        post_path = base
        fig_pre.savefig(pre_path, dpi=150, bbox_inches="tight")
        fig_post.savefig(post_path, dpi=150, bbox_inches="tight")
        print(f"\nSaved {pre_path}")
        print(f"Saved {post_path}")
    if save_path:
        plt.close(fig_pre)
        plt.close(fig_post)
    else:
        plt.show()


def main():
    parser = argparse.ArgumentParser(
        description="3-panel sensor-trace plot for a remount-correction "
                    "session (pre-mount, Pass 1, Pass 2).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("csv_file", type=str,
                        help="remount_session_*.csv from controller_adp")
    parser.add_argument("--save", type=str, default=None,
                        help="Save figure to this path")
    parser.add_argument("--xmax-pre",    type=float, default=None,
                        help="'Pre-mount' panel x-limit (s)")
    parser.add_argument("--xmax-during", type=float, default=None,
                        help="'During Pass 1' panel x-limit (s)")
    parser.add_argument("--xmax-after1", type=float, default=None,
                        help="'After Pass 1' panel x-limit (s)")
    parser.add_argument("--xmax-after2", type=float, default=None,
                        help="'After Pass 2' panel x-limit (s)")
    parser.add_argument("--raw-only", action="store_true",
                        help="Do not draw the corrected traces in the 'After' panels")
    parser.add_argument("--linewidth", type=float, default=7.0,
                        help="Line width for traces (default 7.0)")
    parser.add_argument("--sensors", type=int, nargs="+", default=None,
                        metavar="S",
                        help="Sensor indices to plot (e.g. '--sensors 0 2 3 4' "
                             "for 4 of 5). Must match column ids in the CSV. "
                             "Default: all available sensors.")
    args = parser.parse_args()

    if not Path(args.csv_file).exists():
        parser.error(f"file not found: {args.csv_file}")

    plot_session(args.csv_file, save_path=args.save,
                 xmax_pre=args.xmax_pre,
                 xmax_during=args.xmax_during,
                 xmax_after1=args.xmax_after1,
                 xmax_after2=args.xmax_after2,
                 show_corrected=not args.raw_only,
                 linewidth=args.linewidth,
                 select_sensors=args.sensors)


if __name__ == "__main__":
    main()
