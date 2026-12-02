# CapGaze artifact

This repository accompanies **“CapGaze: Capacitive Sensing-based Eye Tracking on XR and AI Smart Glasses”** by Majd Khalaf, Guodong Chen, Aidan Hanson, and Mallesham Dasari.

It provides:

- the released study records used by the paper’s empirical figures and tables;
- one command that plots the study data and exports result tables;
- the acquisition and processing software for collecting a new session; and
- the Teensy firmware and hardware construction files.

The result workflow covers figures and tables computed from recorded measurements. Photographs, hardware drawings, and explanatory system diagrams remain presentation material in the paper.

## Generate figures and tables

The recommended path is Docker. From the repository root:

```sh
docker build -t capgaze-ae .
docker run --rm --network none -v "$PWD":/artifact capgaze-ae
```

Docker mounts the repository at `/artifact`. Generated files persist in the host checkout under `results/`.

```text
results/
├── figures/
│   ├── capacitive_perturbation.png
│   ├── blink_reflectance.png
│   ├── remount_sensitivity.png
│   ├── remount_reflectance.png
│   ├── remount_session_premount.png
│   ├── remount_session.png
│   ├── pre_rotation.png
│   ├── cdf_mean_gaze.png
│   ├── in_session_angular_error.png
│   ├── cross_session_angular_error_plot.png
│   ├── remount_cdf.png
│   └── shapes_bar.png
├── tables/
│   ├── ablation_results.csv
│   ├── grid_glide_results.csv
│   └── model_results.csv
└── metrics.json
```

Docker Compose runs the same command:

```sh
docker compose run --rm artifact
```

No GPU, network access, API key, or sensing hardware is required. All inputs are included in `data/`.

### Local Python

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
./run_all.sh
```

`run_all.sh` directly invokes `analysis/paper_figures.py`. It does not alter the released dataset.

## Paper result map

| Paper result | Generated output | Released input |
| --- | --- | --- |
| Figure 2: capacitive perturbation heatmap | `results/figures/capacitive_perturbation.png` | `data/signals/capacitive_perturbation/sensor_stream_150818.csv` |
| Figure 4: blink reflectance and thresholds | `results/figures/blink_reflectance.png` | `data/signals/blink_reflectance/rpr_stream_210518.csv` |
| Figure 6: remount sensitivity | `results/figures/remount_sensitivity.png` | `data/signals/remount_sensitivity/remount_study_20260506_144401.csv` |
| Figure 7: removal and remount reflectance | `results/figures/remount_reflectance.png` | `data/signals/remount_reflectance/rpr_stream_103618.csv` |
| Figure 9: static-arc pilot participant error | `results/figures/pre_rotation.png` | `data/pilot/*/sample_metrics.csv.gz` |
| Figure 10: representative participant error CDF | `results/figures/cdf_mean_gaze.png` | `data/main/M08/sample_metrics.csv.gz` |
| Figure 11: in-session participant error | `results/figures/in_session_angular_error.png` | `data/main/*/sample_metrics.csv.gz` |
| Figure 13(a): before-remount sensor trace | `results/figures/remount_session_premount.png` | `data/signals/remount_session/remount_session_20260603_171539.csv` |
| Figure 13(b): remount correction sensor traces | `results/figures/remount_session.png` | `data/signals/remount_session/remount_session_20260603_171539*` |
| Figure 14: remount-correction CDF | `results/figures/remount_cdf.png` | `data/main/*/sample_metrics.csv.gz` |
| Figure 15: five-remount participant error | `results/figures/cross_session_angular_error_plot.png` | `data/main/*/sample_metrics.csv.gz` |
| Figure 17: shape-task hit counts | `results/figures/shapes_bar.png` | `data/shape_trials.csv` |
| Processing ablations | `results/tables/ablation_results.csv` | `data/ablation_results.csv` |
| Calibration grid/glide sweep | `results/tables/grid_glide_results.csv` | `data/grid_glide_results.csv` |
| Regression-model benchmark | `results/tables/model_results.csv` | `data/model_results.csv` |

The console and `results/metrics.json` report the gaze-error and shape-task metrics. The signal plots also print remount baseline and correction statistics.

## Data used for the figures

The plotting script reads per-sample angular errors and eligibility flags from the processed main and pilot records to plot gaze accuracy. For the shape-task figure, it counts hits by shape from the trial records.

Figures 2, 4, 6, 7, and 13 read the sensor and reflectance recordings in `data/signals/`. Figure 2 generates the heatmap without the eye illustrations. Figure 4 retains the paper’s fixed duration labels; these annotations are not computed by the blink detector. Figure 13 uses the session CSV and its calibration metadata.

Participant records contain only the processed per-sample errors used for plotting. Raw sensor and reflectance streams from the participant sessions are not released.

## Dataset layout

| Path | Contents |
| --- | --- |
| `data/signals/` | Sensor and reflectance recordings for Figures 2, 4, 6, 7, and 13 |
| `data/main/` | Main participant per-sample errors, including remount results |
| `data/pilot/` | Static-arc pilot per-sample errors |
| `data/*.csv` | Released aggregate study results |

Per-sample tables are gzip-compressed and readable with standard CSV tools.

## Collect new data

New collection requires the CapGaze frame, Teensy 3.2, five electrodes, RPR-220 event sensor, a configured presentation display, and access to the board’s serial port. Review `hardware/wiring.md` and `hardware/BOM.csv` before connecting or wearing the prototype.

Build and upload the firmware with PlatformIO:

```sh
pio run --project-dir firmware
pio run --project-dir firmware --target upload
```

Copy `software/config.json` and set the actual screen resolution, measured display dimensions, eye-to-screen distance, sample rate, and protocol parameters. Then record into a new directory:

```sh
python software/acquire.py \
  --port /dev/cu.usbmodemYOUR_DEVICE \
  --config software/config.json \
  --out results/new_session
```

Each capacitive value saved in a new session is the mean of 100 consecutive firmware reads. The requested frame rate remains configurable in `software/config.json`; actual timing is recorded in the output.

Add `--remount` to include the guided remount sequence. Acquisition refuses to overwrite an existing directory and retains partial raw files after an abort.

## Repository structure

```text
analysis/    figure and table generation
data/        released study records and aggregate results
firmware/    Teensy acquisition firmware
hardware/    wiring, bill of materials, and printable frame
software/    acquisition, serial protocol, calibration, prediction, and metrics
```

## Citation and license

Please cite the CapGaze paper when using this artifact. Author metadata is provided in `CITATION.cff`.

The software, analysis code, documentation, and hardware design files are released under the MIT License. Study data and manuscript material should be redistributed only where the authors have the necessary rights and approvals.

For artifact questions, open an issue in the public repository or contact Majd Khalaf at `khalaf.m@northeastern.edu`.
