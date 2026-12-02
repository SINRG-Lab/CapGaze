"""Generate CapGaze study figures and export result tables."""
import argparse
import csv
import gzip
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

from paper_style import canvas

ROOT = Path(__file__).resolve().parents[1]
SHAPES = ['disc', 'diamond', 'triangle', 'star', 'hex']


def read(path):
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, 'rt', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def build(data, out):
    data, out = Path(data).resolve(), Path(out).resolve()
    plots, tables = out / 'figures', out / 'tables'
    plots.mkdir(parents=True, exist_ok=True)
    tables.mkdir(parents=True, exist_ok=True)

    plt.rcParams.update({
        'font.size': 16,
        'axes.labelsize': 18,
        'axes.linewidth': .8,
        'pdf.fonttype': 42,
        'ps.fonttype': 42,
        'savefig.facecolor': 'white',
    })

    main_ids = [f'M{i:02d}' for i in range(1, 16)]
    pilot_ids = [f'P{i:02d}' for i in range(1, 7)]
    main_samples = {p: read(data / 'main' / p / 'sample_metrics.csv.gz') for p in main_ids}
    pilot_samples = {p: read(data / 'pilot' / p / 'sample_metrics.csv.gz') for p in pilot_ids}
    trials = read(data / 'shape_trials.csv')

    def selected(rows, phases, field='error_deg'):
        phases = {phases} if isinstance(phases, str) else set(phases)
        values = np.asarray([
            float(row[field]) for row in rows
            if row['phase'] in phases and float(row['eligible']) == 1
        ])
        if not len(values):
            raise ValueError(f'No eligible samples for phases {sorted(phases)} and field {field}')
        return values

    in_session = [float(selected(main_samples[p], 'test').mean()) for p in main_ids]
    remount_means = [
        float(np.mean([
            selected(main_samples[p], f'remount_test_{k}').mean()
            for k in range(1, 6)
        ]))
        for p in main_ids
    ]
    pilot_means = [float(selected(pilot_samples[p], 'test').mean()) for p in pilot_ids]

    def save(fig, name):
        fig.canvas.draw()
        fig.savefig(plots / f'{name}.png', dpi=200)
        plt.close(fig)

    def bar(values, size, color, edge, ylabel, ylim, ticks):
        name = ('pre_rotation' if len(values) == 6 else
                'in_session_angular_error' if size[0] == 950 else
                'cross_session_angular_error_plot')
        serif = name == 'pre_rotation'
        fig, ax = canvas(
            name,
            serif=serif,
            tick_size=22 if serif else 11 if size[0] == 950 else 17,
            label_size=23 if serif else 20.5,
            spine_width=1 if serif else .65,
        )
        x = np.arange(1, len(values) + 1)
        ax.bar(x, values, width=.65 if serif else .75, color=color, edgecolor=edge, linewidth=.8)
        ax.set(xlabel='User ID', ylabel=ylabel, ylim=ylim, xticks=x, yticks=ticks)
        ax.grid(axis='y', linestyle=':' if serif else '-', color='#b0b0b0', alpha=.5 if serif else .3, linewidth=.7)
        ax.set_axisbelow(True)
        ax.tick_params(axis='x', labelsize=22 if serif else 11 if size[0] == 950 else 17)
        ax.set_xlim(.4, len(values) + .6)
        ax.xaxis.labelpad = 5
        ax.yaxis.labelpad = 4
        return fig

    save(bar(pilot_means, (1254, 1254), '#fa870d', '#df5900',
             'Average Angular\nError (deg)', (0, 30), [0, 10, 20, 30]), 'pre_rotation')
    save(bar(in_session, (950, 950), '#1d76b5', '#263d48',
             'Average Angular Error (deg)', (0, 5), range(6)), 'in_session_angular_error')
    save(bar(remount_means, (1656, 950), '#289f2a', '#245b23',
             'Average Angular Error (deg)', (0, 5), range(6)), 'cross_session_angular_error_plot')

    assert all(sum(row['label'] == shape for row in trials) == 60 for shape in SHAPES)
    hits = [sum(int(row['hit']) for row in trials if row['label'] == shape) for shape in SHAPES]
    fig, ax = canvas('shapes_bar', serif=True, tick_size=42, label_size=48, spine_width=1.5)
    ax.bar([shape.title() for shape in SHAPES], hits, width=.62, color='#2ecc71', edgecolor='black', linewidth=1.25)
    ax.set(ylabel='Attempts', ylim=(0, 60), yticks=range(0, 61, 10))
    ax.set_xlim(-.54, 4.54)
    ax.grid(axis='y', linestyle='--', color='#b0b0b0', alpha=.55, linewidth=.65)
    ax.set_axisbelow(True)
    ax.tick_params(length=5, width=1.25, pad=4)
    ax.yaxis.labelpad = 3
    save(fig, 'shapes_bar')

    representative = np.sort(selected(main_samples['M08'], 'test'))
    fig, ax = canvas('cdf_mean_gaze', serif=True, tick_size=28, label_size=28, spine_width=1)
    ax.plot(representative, np.arange(1, len(representative) + 1) / len(representative), color='#1058fe', linewidth=6.5)
    ax.set(xlabel='Angular gaze error (°)', ylabel='CDF', xlim=(0, 4), ylim=(0, 1),
           xticks=range(5), yticks=np.linspace(0, 1, 6))
    ax.grid(linestyle=(0, (3, 3)), color='#777777', linewidth=.8)
    ax.xaxis.labelpad = 2
    ax.yaxis.labelpad = 0
    save(fig, 'cdf_mean_gaze')

    remount_phases = [f'remount_test_{k}' for k in range(1, 6)]

    def pooled(field):
        return np.concatenate([selected(main_samples[p], remount_phases, field) for p in main_ids])

    remount_curves = [
        (pooled('uncorrected_error_deg'), 'Uncorrected', '#ef4435', '-'),
        (pooled('short_corrector_error_deg'), 'ShortCorrector', '#3498db', '--'),
        (pooled('kl_corrector_error_deg'), 'KLCorrector', '#27ae60', '-.'),
    ]
    fig, ax = canvas('remount_cdf', serif=True, tick_size=30, label_size=38, spine_width=1)
    for values, label, color, linestyle in remount_curves:
        x = np.sort(values)
        ax.plot(x, np.arange(1, len(x) + 1) / len(x), label=label, color=color,
                linestyle=linestyle, linewidth=4.5)
    ax.set(xlabel='Angular gaze error (°)', ylabel='CDF', xlim=(0, 47.5), ylim=(0, 1),
           xticks=[0, 10, 20, 30, 40], yticks=np.linspace(0, 1, 6))
    ax.grid(alpha=.18)
    ax.legend(loc='lower right', fontsize=24, edgecolor='black')
    ax.xaxis.labelpad = 2
    ax.yaxis.labelpad = 2
    save(fig, 'remount_cdf')

    metrics = {
        'in_session_mean_deg': float(np.mean(in_session)),
        'remount_mean_deg': float(np.mean(remount_means)),
        'pilot_mean_deg': float(np.mean(pilot_means)),
        'shape_hits': dict(zip(SHAPES, hits)),
        'shape_total_hits': sum(hits),
        'shape_trials': len(trials),
        'representative_median_deg': float(np.median(representative)),
        'representative_p90_deg': float(np.quantile(representative, .9)),
        'remount_kl_p95_deg': float(np.quantile(pooled('kl_corrector_error_deg'), .95)),
        'remount_short_p95_deg': float(np.quantile(pooled('short_corrector_error_deg'), .95)),
    }
    (out / 'metrics.json').write_text(json.dumps(metrics, indent=2) + '\n')

    ablation = read(data / 'ablation_results.csv')
    ablation_rows = []
    for variant in ['full', 'no_interactions', 'no_event_freeze', 'no_shield_no_ema']:
        rows = [row for row in ablation if row['variant'] == variant]
        ablation_rows.append({
            'variant': variant,
            'mean_settled_error_deg': float(np.mean([float(row['settled_mean_deg']) for row in rows])),
            'mean_all_sample_error_deg': float(np.mean([float(row['all_sample_mean_deg']) for row in rows])),
        })
    write_csv(tables / 'ablation_results.csv', ablation_rows)

    grid = read(data / 'grid_glide_results.csv')
    grid_rows = []
    for side in [25, 20, 15, 10, 5]:
        for seconds in [.1, .4, .5, .75, 1.]:
            values = [
                float(row['settled_mean_deg']) for row in grid
                if int(row['grid_side']) == side and float(row['glide_seconds']) == seconds
            ]
            grid_rows.append({
                'grid_side': side,
                'glide_seconds': seconds,
                'mean_settled_error_deg': float(np.mean(values)),
            })
    write_csv(tables / 'grid_glide_results.csv', grid_rows)

    model_rows = [{
        'model': row['model'],
        'participant_mean_deg': float(row['participant_mean_deg']),
        'training_total_seconds': float(row['training_total_seconds']),
        **({'convergence_warnings': int(row['convergence_warnings'])} if 'convergence_warnings' in row else {}),
    } for row in read(data / 'model_results.csv')]
    write_csv(tables / 'model_results.csv', model_rows)

    from signal_figures import build as build_signals
    build_signals(data, plots)

    print(json.dumps(metrics, indent=2))
    print(f'Figures: {plots}')
    print(f'Tables: {tables}')
    print(f'Metrics: {out / "metrics.json"}')
    return metrics


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'data')
    parser.add_argument('--out', type=Path, default=ROOT / 'results')
    args = parser.parse_args()
    build(args.data, args.out)
