# Analysis entry points

`paper_figures.py` is the artifact's default command. It reads the released study records and writes eleven paper figures (twelve PNG files), three result tables, and numerical metrics under `results/`:

```sh
./run_all.sh
# equivalent to:
python analysis/paper_figures.py --data data --out results
```

`paper_style.py` holds the plot geometry used by `paper_figures.py`.

`signal_figures.py` generates Figures 2, 4, 6, 7, and 13 using the sensor plotting modules and recordings in `data/signals/`.
