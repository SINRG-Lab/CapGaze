"""Record a baseline, calibration, and held-out target session."""
import argparse
from pathlib import Path
from capture import capture
from pipeline import load_config,process
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--port',required=True)
p.add_argument('--out',type=Path,required=True)
p.add_argument('--config',type=Path,default=Path(__file__).with_name('config.json'))
p.add_argument('--remount',action='store_true')
a=p.parse_args();capture(load_config(a.config),a.out,a.port,a.remount);process(a.out)
