#!/usr/bin/env python3
"""Plot sensor heatmaps and reflectance traces."""

import argparse
import numpy as np
import matplotlib as mpl
import matplotlib.pyplot as plt
from paper_style import SERIF

from pathlib import Path

from drift_detector import compute_robust_baseline

mpl.rcParams["font.family"]         = SERIF
mpl.rcParams["mathtext.fontset"]    = "stix"
mpl.rcParams["axes.linewidth"]      = 2.6

SENSOR_COUNT = 5
BIN_WIDTH = 0.25  # seconds per time bin

CBAR_LABEL = "c_P"
RPR_YLABEL = "Reflectance"

_BLINK_BLUE = "#1973eb"
_MAD_RED    = "#ff0000"

PAPER_FIGURES = {
    2: dict(
        row_width=11.8, row_height=0.76, row_gap=0.26,      # inches
        cbar_width=0.30, cbar_gap=0.38,
        margins=dict(left=1.05, right=1.75, bottom=1.10, top=0.10),
        row_label_size=34, tick_label_size=28, label_size=34,
        cbar_tick_size=22, cbar_label_size=40,
        frame_lw=1.2, tick_length=12, tick_width=1.2,
        grid=dict(color="0.55", linestyle="--", linewidth=1.0),
    ),
    4: dict(
        axes_size=(11.48, 3.73), margins=dict(left=1.45, bottom=1.20, right=0.15, top=0.15),
        xlim=(None, 14.55),                 # paper crops the time axis at 14.55 s
        trace=dict(color="#3498db", linewidth=2.0), thresholds=True,
        vlines=[dict(x=x, color="0.75", linewidth=5.0, linestyle=(5.4, (4.2, 3.2)))
                for x in (2.61, 3.05, 5.00, 5.86, 7.75, 8.22, 10.15, 11.07)],
        texts=(
            [dict(x=x, y=133.5, s=s, size=37) for x, s in
             ((0.50, "Presaccadic"), (4.45, "Intersaccadic"),
              (8.63, "Postsaccadic"), (12.63, "Intersaccadic"))]
            + [dict(x=x, y=115.0, s="Blink", size=37, weight="bold")
               for x in (0.56, 4.47, 8.64, 12.64)]
            + [dict(x=x, y=21.4, s=s, size=37) for x, s in
               ((2.91, "300ms"), (5.58, "700ms"), (8.11, "400ms"), (10.88, "800ms"))]
            + [dict(x=13.58, y=62.2, s="MAD", size=42, weight="bold", color=_MAD_RED)]
        ),
        arrows=(
            [dict(tail=t, head=h, color=_BLINK_BLUE, linewidth=4.5, mutation_scale=50)
             for t, h in (((1.57, 115.1), (2.88, 101.2)), ((5.38, 115.5), (5.81, 100.1)),
                          ((9.03, 108.3), (8.36, 91.4)), ((11.56, 118.2), (10.89, 95.7)))]
            + [dict(tail=(a, 8.7), head=(b, 8.7), style="<|-|>", color="black",
                    linewidth=2.5, mutation_scale=22)
               for a, b in ((2.51, 3.07), (4.96, 5.83), (7.67, 8.30), (10.16, 11.07))]
            + [dict(tail=t, head=h, color=_MAD_RED, linewidth=5.0, mutation_scale=50)
               for t, h in (((12.67, 61.4), (11.13, 71.3)), ((13.56, 54.0), (12.39, 5.8)))]
        ),
    ),
    7: dict(
        axes_size=(8.45, 2.71), margins=dict(left=1.45, bottom=1.20, right=0.15, top=0.15),
        xlim=(0, 10),
        trace=dict(color="#4F81BD", linewidth=5.0), thresholds=False,
        tick_label_size=31, spine_width=1.5, ymajor=250, xlabel_pad=13,
        tick_major=dict(length=7, width=1.5), tick_minor=dict(length=3.5, width=1.0),
        hide_ytick_labels=(0,),
        vlines=[dict(x=x, color="#848484", linewidth=6.4, linestyle=(6.7, (4.1, 3.1)),
                     span=(1.0, -0.01))       # runs just past the bottom spine
                for x in (3.13, 5.81, 8.05)],
        texts=[dict(x=x, y=663.5, s=s, size=17.5, weight="bold", family="DejaVu Sans")
               for x, s in ((1.64, "Frame\nRemoved"), (4.39, "Frame\nRemounted"),
                            (7.08, "New\nBaseline"))],
        arrows=[dict(tail=t, head=h, color="black", linewidth=3.2, mutation_scale=26)
                for t, h in (((1.64, 555), (2.96, 355)), ((4.38, 553), (5.75, 395)),
                             ((7.08, 560), (7.91, 397)))],
    ),
}


def _axes_in_inches(size, margins):
    """Create axes with dimensions in inches."""
    aw, ah = size
    W = margins["left"] + aw + margins["right"]
    H = margins["bottom"] + ah + margins["top"]
    fig = plt.figure(figsize=(W, H))
    ax = fig.add_axes([margins["left"] / W, margins["bottom"] / H, aw / W, ah / H])
    return fig, ax


def _draw_annotations(ax, spec):
    """Draw labels, arrows, and event markers."""
    for v in spec.get("vlines", ()):
        v = dict(v)
        x = v.pop("x")
        y_top, y_bottom = v.pop("span", (1.0, 0.0))   # axes fraction, drawn top → bottom
        ax.plot([x, x], [y_top, y_bottom], transform=ax.get_xaxis_transform(),
                clip_on=False, zorder=2, **v)
    for t in spec.get("texts", ()):
        t = dict(t)
        x, y, s = t.pop("x"), t.pop("y"), t.pop("s")
        ax.text(x, y, s, ha="center", va="center", zorder=6, clip_on=False,
                fontsize=t.pop("size"), fontweight=t.pop("weight", "normal"),
                color=t.pop("color", "black"), **t)
    for a in spec.get("arrows", ()):
        ax.annotate("", xy=a["head"], xytext=a["tail"], annotation_clip=False, zorder=6,
                    arrowprops=dict(arrowstyle=a.get("style", "-|>"), color=a["color"],
                                    linewidth=a["linewidth"],
                                    mutation_scale=a["mutation_scale"],
                                    shrinkA=0, shrinkB=0))


def plot_intensity(csv_file, sensors=None, save_path=None, sensor_names=None, paper=None):
    """Plot a heatmap for each sensor."""
    if paper is not None:
        return _plot_intensity_paper(csv_file, sensors, save_path, sensor_names,
                                     PAPER_FIGURES[paper])

    sensors, t_max, binned_rows = _binned_perturbation(csv_file, sensors)
    n_sensors = len(sensors)

    FONT_SIZE  = 28
    LABEL_SIZE = 34
    plt.rcParams.update({"font.size": FONT_SIZE})

    fig, axes = plt.subplots(n_sensors, 1, figsize=(14, 10),
                             sharex=True, squeeze=False)
    fig.subplots_adjust(hspace=0)

    last_im = None
    for row, s in enumerate(sensors):
        ax = axes[row, 0]
        binned = binned_rows[s]

        im = ax.imshow(
            binned[np.newaxis, :],
            aspect="auto",
            origin="upper",
            cmap="jet",
            vmin=-200, vmax=150,
            extent=[0, t_max, 1, 0],
        )
        last_im = im

        ax.set_yticks([0.5])
        label = sensor_names.get(s, f"S{s}") if sensor_names else f"S{s}"
        ax.set_yticklabels([label], fontsize=FONT_SIZE)
        ax.set_ylabel("")
        ax.tick_params(axis="both", which="major",
                       labelsize=FONT_SIZE, width=2.2, length=9, pad=6)
        ax.tick_params(axis="both", which="minor", width=1.4, length=5)

        ax.grid(which="major", axis="x", linestyle="--", linewidth=0.8, alpha=0.7)
        ax.grid(which="minor", axis="x", linestyle="--", linewidth=0.2, alpha=0.5)

        ax.spines["left"].set_visible(True)
        ax.spines["right"].set_visible(True)
        ax.spines["top"].set_visible(row == 0)
        ax.spines["bottom"].set_visible(row == n_sensors - 1)

        if row < n_sensors - 1:
            ax.tick_params(labelbottom=False)

    cbar = fig.colorbar(last_im, ax=axes[:, 0], pad=0.06, fraction=0.04,
                        ticks=np.arange(-200, 151, 25))
    cbar.set_label(CBAR_LABEL, fontsize=64)
    cbar.ax.tick_params(labelsize=FONT_SIZE, width=2.2, length=7)
    cbar.outline.set_linewidth(2.6)

    ax_bottom = axes[-1, 0]
    ax_bottom.set_xlabel(r"Time (s)", fontsize=LABEL_SIZE)
    ax_bottom.set_xticks(np.arange(0, t_max, 1.0))
    ax_bottom.set_xticks(np.arange(0, t_max + 0.05, 0.05), minor=True)
    ax_bottom.tick_params(axis="x", which="major",
                          labelsize=FONT_SIZE, width=2.2, length=9, pad=6)

    plt.tight_layout()
    plt.subplots_adjust(right=0.88)

    if save_path:
        fig.savefig(save_path, dpi=150, bbox_inches="tight")
        print(f"Saved to {save_path}")
    if save_path:
        plt.close(fig)
    else:
        plt.show()


def _binned_perturbation(csv_file, sensors):
    """Subtract the first-bin baseline and average readings into time bins."""
    data = np.loadtxt(csv_file, delimiter=",", skiprows=1)
    times = data[:, 0]
    all_sensors = data[:, 1:]  # shape (N, SENSOR_COUNT)

    if sensors is None:
        sensors = list(range(min(SENSOR_COUNT, all_sensors.shape[1])))

    baseline_mask = times < times[0] + BIN_WIDTH
    baselines = all_sensors[baseline_mask].mean(axis=0)  # (SENSOR_COUNT,)

    t_max = np.ceil(times[-1] / BIN_WIDTH) * BIN_WIDTH
    bin_edges = np.arange(0, t_max + BIN_WIDTH, BIN_WIDTH)
    bin_idx = np.digitize(times, bin_edges) - 1
    n_bins = len(bin_edges) - 1

    rows = {}
    for s in sensors:
        raw = all_sensors[:, s]
        binned = np.zeros(n_bins)
        for b in range(n_bins):
            mask = bin_idx == b
            if mask.any():
                binned[b] = raw[mask].mean() - baselines[s]
        rows[s] = binned
    return sensors, t_max, rows


def _plot_intensity_paper(csv_file, sensors, save_path, sensor_names, spec):
    """Plot the Figure 2 heatmap."""
    sensors, t_max, binned_rows = _binned_perturbation(csv_file, sensors)
    n = len(sensors)
    m = spec["margins"]
    rw, rh, gap = spec["row_width"], spec["row_height"], spec["row_gap"]
    rows_h = n * rh + (n - 1) * gap
    W = m["left"] + rw + m["right"]
    H = m["bottom"] + rows_h + m["top"]

    with mpl.rc_context({"axes.unicode_minus": False}):   # paper prints "-25", not "−25"
        fig = plt.figure(figsize=(W, H))
        last_im = None
        for row, s in enumerate(sensors):
            y0 = m["bottom"] + rows_h - (row + 1) * rh - row * gap
            ax = fig.add_axes([m["left"] / W, y0 / H, rw / W, rh / H])
            last_im = ax.imshow(binned_rows[s][np.newaxis, :], aspect="auto",
                                origin="upper", cmap="jet", vmin=-200, vmax=150,
                                extent=[0, t_max, 1, 0])
            ax.set_xlim(0, t_max)
            ax.set_xticks(np.arange(0, t_max, 1.0))
            ax.set_yticks([0.5])
            label = sensor_names.get(s, f"S{s}") if sensor_names else f"S{s}"
            ax.set_yticklabels([label])
            ax.tick_params(axis="y", length=0, labelsize=spec["row_label_size"], pad=8)
            ax.tick_params(axis="x", which="major", length=spec["tick_length"],
                           width=spec["tick_width"], labelsize=spec["tick_label_size"],
                           labelbottom=(row == n - 1), pad=6)
            ax.grid(which="major", axis="x", **spec["grid"])
            for spine in ax.spines.values():
                spine.set_linewidth(spec["frame_lw"])
            if row == n - 1:
                ax.set_xlabel("Time (s)", fontsize=spec["label_size"])

        cax = fig.add_axes([(m["left"] + rw + spec["cbar_gap"]) / W, m["bottom"] / H,
                            spec["cbar_width"] / W, rows_h / H])
        cbar = fig.colorbar(last_im, cax=cax, ticks=np.arange(-200, 151, 25))
        cbar.set_label(CBAR_LABEL, fontsize=spec["cbar_label_size"])
        cbar.ax.tick_params(labelsize=spec["cbar_tick_size"], width=spec["tick_width"],
                            length=spec["tick_length"] * 0.5)
        cbar.outline.set_linewidth(spec["frame_lw"])

        if save_path:
            fig.savefig(save_path, dpi=300, bbox_inches="tight")
            print(f"Saved to {save_path}")
    if save_path:
        plt.close(fig)
    else:
        plt.show()


_LINE_COLORS = ["black", "red", "#3498db", "#f39c12", "#2ecc71"]


def plot_streams_lines(csv_file, sensors=None, save_path=None, sensor_names=None):
    """Plot sensor readings relative to their baseline."""
    data = np.loadtxt(csv_file, delimiter=",", skiprows=1)
    times = data[:, 0]
    all_sensors = data[:, 1:]
    n_avail = all_sensors.shape[1]

    if sensors is None:
        sensors = list(range(min(SENSOR_COUNT, n_avail)))

    baseline_mask = times < times[0] + BIN_WIDTH
    if not baseline_mask.any():
        baseline_mask = np.arange(min(50, len(times))) < 50
    baselines = all_sensors[baseline_mask].mean(axis=0)

    FONT_SIZE  = 28
    LABEL_SIZE = 34
    plt.rcParams.update({"font.size": FONT_SIZE})

    fig, ax = plt.subplots(figsize=(14, 7))

    for s in sensors:
        if s >= n_avail:
            print(f"  Skipping sensor {s}: only {n_avail} channels in CSV")
            continue
        signal = all_sensors[:, s] - baselines[s]
        color = _LINE_COLORS[s % len(_LINE_COLORS)]
        label = sensor_names.get(s, f"S{s}") if sensor_names else f"S{s}"
        ax.plot(times, signal, color=color, linewidth=4.0, label=label)

    ax.axhline(0, color="gray", linewidth=1.5, linestyle="--", alpha=0.6, zorder=1)

    ax.set_xlabel(r"Time (s)", fontsize=LABEL_SIZE)
    ax.set_ylabel(r"Sensor $-$ baseline", fontsize=LABEL_SIZE)
    ax.set_xlim([times[0], times[-1]])
    ax.tick_params(axis="both", which="major",
                   labelsize=FONT_SIZE, width=2.2, length=9, pad=6)
    ax.tick_params(axis="both", which="minor", width=1.4, length=5)
    ax.grid(which="major", linestyle="--", linewidth=0.8, alpha=0.7)
    ax.grid(which="minor", linestyle="--", linewidth=0.2, alpha=0.5)
    ax.minorticks_on()
    for spine in ax.spines.values():
        spine.set_linewidth(2.6)

    ax.legend(fontsize=FONT_SIZE - 4, loc="best", ncol=min(len(sensors), 5))

    plt.tight_layout()

    if save_path:
        fig.savefig(save_path, dpi=150, bbox_inches="tight")
        print(f"Saved to {save_path}")
    if save_path:
        plt.close(fig)
    else:
        plt.show()


def plot_rpr_intensity(csv_file, save_path=None,
                       baseline_window=200, blink_sigma=3.8,
                       recovery_sigma=0.5, recovery_hold_ms=200, paper=None, **kwargs):
    """Plot reflectance and blink thresholds."""
    spec = PAPER_FIGURES[paper] if paper is not None else None
    data = np.loadtxt(csv_file, delimiter=",", skiprows=1)
    if data.ndim == 1:
        data = data.reshape(1, -1)

    times = data[:, 0]
    rpr   = data[:, 1]
    N     = len(times)

    dt = float(np.median(np.diff(times))) if N > 1 else 0.05
    baseline, rolling_std, in_event = compute_robust_baseline(
        rpr, dt=dt, window=baseline_window,
        k_in=blink_sigma, k_out=recovery_sigma, hold_ms=recovery_hold_ms,
    )
    in_blink = in_event

    min_dur = 0.400  # seconds
    half    = int(min_dur / (2 * dt))
    expanded = in_blink.copy()
    for i in np.where(in_blink)[0]:
        expanded[max(0, i - half): min(N, i + half + 1)] = True
    in_blink = expanded

    spec = spec or {}
    FONT_SIZE  = spec.get("tick_label_size", 28)
    LABEL_SIZE = 34

    if "axes_size" in spec:
        fig, ax = _axes_in_inches(spec["axes_size"], spec["margins"])
    else:
        fig, ax = plt.subplots(figsize=(14, 5))

    ax.plot(times, rpr, zorder=3, **spec.get("trace", dict(color="#3498db", linewidth=2.0)))

    thr_mask = times >= 1.0
    if spec.get("thresholds", True):
        ax.plot(times[thr_mask], (baseline + blink_sigma * rolling_std)[thr_mask],
                color="#e74c3c", linewidth=2.0, linestyle="--")
        ax.plot(times[thr_mask], (baseline - blink_sigma * rolling_std)[thr_mask],
                color="#e74c3c", linewidth=2.0, linestyle="--")

    if paper is None:
        Y_LO, Y_HI = -50, 150
        series_max = max(rpr.max(),
                         (baseline + blink_sigma * rolling_std)[thr_mask].max() if thr_mask.any() else rpr.max())
        series_min = min(rpr.min(),
                         (baseline - blink_sigma * rolling_std)[thr_mask].min() if thr_mask.any() else rpr.min())
        if series_min >= Y_LO and series_max <= Y_HI:
            ax.set_ylim(Y_LO, Y_HI)
    if "xlim" in spec:
        ax.set_xlim(*spec["xlim"])

    ax.set_xlabel(r"Time (s)", fontsize=LABEL_SIZE, labelpad=spec.get("xlabel_pad", 4.0))
    ax.set_ylabel(RPR_YLABEL, fontsize=LABEL_SIZE)
    if "ymajor" in spec:
        ax.yaxis.set_major_locator(mpl.ticker.MultipleLocator(spec["ymajor"]))
    major = spec.get("tick_major", dict(width=2.2, length=9))
    minor = spec.get("tick_minor", dict(width=1.4, length=5))
    ax.tick_params(axis="both", which="major", labelsize=FONT_SIZE, pad=6, **major)
    ax.tick_params(axis="both", which="minor", **minor)
    ax.grid(which="major", linestyle="--", linewidth=0.8, alpha=0.7)
    ax.grid(which="minor", linestyle="--", linewidth=0.2, alpha=0.5)
    ax.minorticks_on()
    for spine in ax.spines.values():
        spine.set_linewidth(spec.get("spine_width", 2.6))

    if spec.get("hide_ytick_labels"):
        hidden = set(spec["hide_ytick_labels"])
        ax.yaxis.set_major_formatter(mpl.ticker.FuncFormatter(
            lambda v, _: "" if v in hidden else f"{v:g}"))

    if spec:
        _draw_annotations(ax, spec)
    else:
        plt.tight_layout()

    if save_path:
        fig.savefig(save_path, dpi=300 if spec else 150, bbox_inches="tight")
        print(f"Saved to {save_path}")
    if save_path:
        plt.close(fig)
    else:
        plt.show()


def main():
    parser = argparse.ArgumentParser(
        description="Plot sensor or RPR stream intensity heatmap"
    )
    parser.add_argument("csv_file", help="Path to sensor_stream or rpr_stream CSV")
    parser.add_argument("--rpr", action="store_true",
                        help="Treat input as an RPR-220 stream (columns: time, rpr)")
    parser.add_argument("--lines", action="store_true",
                        help="Plot capacitive streams as line traces (each centered on its baseline)")
    parser.add_argument("--sensors", type=int, nargs="+", default=None,
                        help="Sensor indices to plot (default: all) — ignored with --rpr")
    parser.add_argument("--save", type=str, default=None,
                        help="Save figure to file instead of showing")
    parser.add_argument("--baseline-window", type=int, default=200,
                        help="RPR baseline sliding window size (default 200)")
    parser.add_argument("--names", type=str, nargs="+", default=None,
                        help="Sensor name mappings as index:label pairs, e.g. 0:left 1:right 2:top")
    parser.add_argument("--paper", type=int, choices=sorted(PAPER_FIGURES), default=None,
                        help="Draw the figure as published in the paper: 2 (heatmap), "
                             "4 or 7 (with --rpr)")
    args = parser.parse_args()
    if args.paper is not None and (args.paper == 2) == args.rpr:
        parser.error("--paper 2 is the capacitive heatmap; --paper 4/7 need --rpr")

    sensor_names = None
    if args.names:
        sensor_names = {}
        for entry in args.names:
            idx, _, label = entry.partition(":")
            if label:
                sensor_names[int(idx)] = label

    if args.rpr:
        plot_rpr_intensity(args.csv_file, save_path=args.save,
                           baseline_window=args.baseline_window, paper=args.paper)
    elif args.lines:
        plot_streams_lines(args.csv_file, sensors=args.sensors, save_path=args.save,
                           sensor_names=sensor_names)
    else:
        plot_intensity(args.csv_file, sensors=args.sensors, save_path=args.save,
                       sensor_names=sensor_names, paper=args.paper)


if __name__ == "__main__":
    main()
