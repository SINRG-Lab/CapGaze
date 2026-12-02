"""Generate the sensor and reflectance figures from saved recordings."""
from pathlib import Path

import matplotlib.pyplot as plt

from paper_style import SERIF


def build(data, plots):
    data, plots = Path(data) / 'signals', Path(plots)
    plots.mkdir(parents=True, exist_ok=True)
    with plt.rc_context():
        plt.rcdefaults()
        from plot_intensity import plot_intensity, plot_rpr_intensity
        from plot_remount_study import plot_sensor_drift
        from plot_remount_session import plot_session

        plt.rcParams.update({'font.family': SERIF, 'mathtext.fontset': 'stix',
                             'axes.linewidth': 2.6})
        plot_intensity(
            data / 'capacitive_perturbation/sensor_stream_150818.csv',
            sensors=[4, 0, 2, 3, 1],
            sensor_names={4: 'SC', 0: 'AC1', 2: 'AC2', 3: 'AC3', 1: 'AC4'},
            paper=2, save_path=plots / 'capacitive_perturbation.png',
        )
        plot_rpr_intensity(
            data / 'blink_reflectance/rpr_stream_210518.csv',
            paper=4, save_path=plots / 'blink_reflectance.png',
        )
        plot_sensor_drift(
            data / 'remount_sensitivity/remount_study_20260506_144401.csv',
            paper=True, save_path=plots / 'remount_sensitivity.png',
        )
        plot_rpr_intensity(
            data / 'remount_reflectance/rpr_stream_103618.csv',
            paper=7, save_path=plots / 'remount_reflectance.png',
        )
        plot_session(
            data / 'remount_session/remount_session_20260603_171539.csv',
            select_sensors=[4], linewidth=7.0,
            save_path=plots / 'remount_session.png',
        )
