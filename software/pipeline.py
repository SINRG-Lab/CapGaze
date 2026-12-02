import csv
import json
from pathlib import Path
import numpy as np

SENSORS = [f'sensor{i}' for i in range(5)]
RAW_HEADER = ['time', 'seq', 'device_us', *SENSORS, 'rpr_seq', 'rpr_off', 'rpr_on',
              'acquisition_us', 'missed', 'tx_dropped', 'flags', 'host_receive_seconds',
              'phase', 'target_id', 'target_x', 'target_y', 'target_age']


def load_config(path):
    c = json.loads(Path(path).read_text())
    g, p, protocol = c['geometry'], c['processing'], c['protocol']
    if c['schema_version'] != 1 or not 10 <= c['sample_rate_hz'] <= 1000:
        raise ValueError('Unsupported config version or sample rate')
    if any(float(v) <= 0 for v in g.values()):
        raise ValueError('Geometry must be positive; use measured screen dimensions')
    if p['median_window'] < 1 or p['median_window'] % 2 == 0 or not 0 < p['ema_alpha'] <= 1:
        raise ValueError('Median window must be positive odd; EMA alpha must be in (0,1]')
    if p['ridge_alpha'] <= 0 or p['settle_seconds'] < 0 or p['blink_sigma'] <= 0:
        raise ValueError('Invalid regression or gating parameters')
    if not 5 <= protocol['grid_side'] <= 25 or protocol['test_targets'] < 2:
        raise ValueError('Invalid calibration/test target count')
    patterns = protocol.get('calibration_patterns', ['horizontal'])
    allowed_patterns = {'horizontal', 'vertical', 'diagonal', 'reverse_horizontal', 'reverse_vertical'}
    if not patterns or len(patterns) != len(set(patterns)) or set(patterns) - allowed_patterns:
        raise ValueError('Calibration patterns must be unique supported scan patterns')
    if protocol.get('glide_seconds', 0) < 0:
        raise ValueError('Glide duration must be non-negative')
    if protocol['calibration_hold_seconds'] <= p.get('calibration_settle_seconds',p['settle_seconds']) or protocol['test_hold_seconds'] <= p['settle_seconds']:
        raise ValueError('Target hold duration must exceed settling duration')
    if protocol['baseline_seconds'] < 1 or protocol['hit_radius_px'] <= 0 or not 0 < protocol['hit_fraction'] <= 1:
        raise ValueError('Invalid baseline or hit criterion')
    return c


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')


def write_csv(path, header, rows):
    with Path(path).open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def read_raw(path):
    import gzip
    path=Path(path)
    if not path.exists() and path.with_suffix(path.suffix+'.gz').exists():path=path.with_suffix(path.suffix+'.gz')
    opener=gzip.open if path.suffix=='.gz' else open
    with opener(path,'rt',newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != RAW_HEADER:
            raise ValueError('raw.csv schema mismatch')
        rows = list(reader)
    if not rows:
        raise ValueError('Empty acquisition')
    for r in rows:
        for k in RAW_HEADER:
            if k != 'phase':
                r[k] = float(r[k])
                if not np.isfinite(r[k]):
                    raise ValueError(f'Non-finite {k}')
    if any(b['time'] <= a['time'] for a,b in zip(rows,rows[1:])):
        raise ValueError('Acquisition timestamps must increase')
    return rows


def calibration_grid(width, height, side, patterns):
    """Cover one grid once, dividing its locations among complementary scan patterns."""
    xs = np.linspace(.15 * width, .85 * width, side)
    ys = np.linspace(.15 * height, .85 * height, side)
    cells = [(row, col, xs[col], ys[row]) for row in range(side) for col in range(side)]
    groups = [[] for _ in patterns]
    for cell in cells:
        groups[(cell[0] + cell[1]) % len(patterns)].append(cell)

    def horizontal(cell):
        row, col, *_ = cell
        return row, col if row % 2 == 0 else -col

    def vertical(cell):
        row, col, *_ = cell
        return col, row if col % 2 == 0 else -row

    def diagonal(cell):
        row, col, *_ = cell
        diagonal_index = row + col
        return diagonal_index, row if diagonal_index % 2 == 0 else -row

    order = {
        'horizontal': horizontal,
        'vertical': vertical,
        'diagonal': diagonal,
        'reverse_horizontal': horizontal,
        'reverse_vertical': vertical,
    }
    result = []
    for name, group in zip(patterns, groups):
        ordered = sorted(group, key=order[name])
        if name.startswith('reverse_'):
            ordered.reverse()
        result.extend((name, x, y) for _, _, x, y in ordered)
    return result


def plan(config, remount=False):
    g, p = config['geometry'], config['protocol']
    w, h = g['width_px'], g['height_px']
    events = []
    end = 0.
    def add(phase, target, x, y, hold, **metadata):
        nonlocal end
        events.append(dict(start=end, end=end+hold, phase=phase, target_id=target,
                           target_x=float(x), target_y=float(y), **metadata))
        end += hold
    add('baseline', -1, w/2, h/2, p['baseline_seconds'])
    patterns = p.get('calibration_patterns', ['horizontal'])
    grid = calibration_grid(w, h, p['grid_side'], patterns)
    glide = p.get('glide_seconds', 0.)
    previous = (w / 2, h / 2)
    for i, (pattern, x, y) in enumerate(grid):
        add('calibration', i, x, y, glide + p['calibration_hold_seconds'],
            scan_pattern=pattern, from_x=float(previous[0]), from_y=float(previous[1]), glide=glide)
        previous = (x, y)
    rng = np.random.default_rng(p['seed'])
    test = rng.uniform([.17*w,.17*h],[.83*w,.83*h],size=(p['test_targets'],2))
    for i,(x,y) in enumerate(test):
        add('test',i,x,y,p['test_hold_seconds'])
    if remount:
        add('remount_pause', -1, w/2, h/2, 8.0)
        # A guided repeat of the calibration distribution, not free-viewing adaptation.
        adaptation_side = p.get('adaptation_grid_side', 7)
        adaptation = calibration_grid(w, h, adaptation_side, ['horizontal'])
        for i,(_,x,y) in enumerate(adaptation):
            add('adaptation',i,x,y,p['calibration_hold_seconds'])
        for i,(x,y) in enumerate(test):
            add('remount_test',i,x,y,p['test_hold_seconds'])
    return events


def condition_batch(raw, reject, window, alpha):
    from scipy.signal import lfilter
    accepted=np.flatnonzero(~reject)
    if not len(accepted): raise ValueError('All samples rejected')
    values=raw[accepted]
    med=np.empty_like(values,dtype=float)
    n=min(window-1,len(values))
    for i in range(n): med[i]=np.median(values[:i+1],axis=0)
    if len(values)>=window:
        rolling=np.lib.stride_tricks.sliding_window_view(values,window,axis=0)
        med[window-1:]=np.median(rolling,axis=-1)
    smoothed,_=lfilter([alpha],[1,-(1-alpha)],med,axis=0,zi=((1-alpha)*med[0])[None,:])
    index=np.maximum(0,np.cumsum(~reject)-1)
    return smoothed[index]


def features(z, interactions=True):
    z = np.atleast_2d(z)
    return np.column_stack([np.ones(len(z)), z, z*z,
                            *([z[:,i]*z[:,j] for i in range(5) for j in range(i+1,5)] if interactions else [])])


def fit_model(x,y,alpha,interactions=True):
    x,y=np.asarray(x,float),np.asarray(y,float)
    if x.shape[1] != 5 or len(x) < 21 or len(x) != len(y):
        raise ValueError('At least 21 calibration targets and five channels required')
    mean=x.mean(axis=0)
    scale=x.std(axis=0)
    if np.any(scale < .1): raise ValueError('Inactive/constant channel: check wiring and calibration')
    phi=features((x-mean)/scale,interactions)
    penalty=np.eye(phi.shape[1])*alpha
    penalty[0,0]=0
    coef=np.linalg.solve(phi.T@phi+penalty, phi.T@y)
    return dict(schema_version=1, feature_order='1,z0..z4,z0^2..z4^2'+(',z0*z1..z3*z4' if interactions else ''),
                sensor_pins=[17,16,19,15,18], interactions=interactions, mean=mean.tolist(), scale=scale.tolist(),
                coefficients=coef.tolist(), ridge_alpha=alpha, calibration_targets=len(x))


def predict(model,x):
    return features((np.asarray(x)-model['mean'])/model['scale'],model.get('interactions',True))@np.asarray(model['coefficients'])


def angular_error(target,pred,geometry):
    g=geometry
    pitch=np.array([g['width_mm']/g['width_px'],g['height_mm']/g['height_px']])
    center=np.array([g['width_px']/2,g['height_px']/2])
    a=np.column_stack([(np.asarray(target)-center)*pitch,np.full(len(target),g['eye_distance_mm'])])
    b=np.column_stack([(np.asarray(pred)-center)*pitch,np.full(len(pred),g['eye_distance_mm'])])
    dot=np.sum(a*b,axis=1)/(np.linalg.norm(a,axis=1)*np.linalg.norm(b,axis=1))
    return np.degrees(np.arccos(np.clip(dot,-1,1)))


def stats(values):
    v=np.asarray(values,float)
    return dict(n=len(v),mean=float(v.mean()),median=float(np.median(v)),p90=float(np.quantile(v,.9)),
                p95=float(np.quantile(v,.95))) if len(v) else None


def process(run=None, *, rows_override=None, config_override=None, session_override=None, export=True, details=False):
    run=Path(run or '.')
    c=config_override if config_override is not None else load_config(run/'config.json')
    session=session_override if session_override is not None else json.loads((run/'session.json').read_text())
    def emit_csv(path, header, values):
        if export: write_csv(path,header,values)
    def emit_json(path, value):
        if export: write_json(path,value)
    if session.get('source', 'dataset') not in ('dataset', 'serial_hardware'):
        raise ValueError('Unknown acquisition source')
    if session.get('source')=='serial_hardware' and not session.get('complete'):
        raise ValueError('Refusing to fit an incomplete hardware capture')
    rows=rows_override if rows_override is not None else read_raw(run/'raw.csv')
    p=c['processing']
    phase=np.array([r['phase'] for r in rows])
    raw=np.array([[r[k] for k in SENSORS] for r in rows])
    target=np.array([[r['target_x'],r['target_y']] for r in rows])
    age=np.array([r['target_age'] for r in rows])
    rpr=np.array([r['rpr_off']-r['rpr_on'] for r in rows])
    baseline=rpr[phase=='baseline']
    if len(baseline)<10: raise ValueError('Need baseline before calibration')
    center=float(np.median(baseline))
    spread=max(3.,float(np.median(np.abs(baseline-center))*1.4826))
    blink=np.abs(rpr-center)>max(p['blink_min_counts'],p['blink_sigma']*spread)
    gate=blink if p.get('event_gate',True) else np.zeros(len(blink),dtype=bool)
    filtered=condition_batch(raw,gate,p['median_window'],p['ema_alpha'])
    threshold=np.where(phase=='calibration',p.get('calibration_settle_seconds',p['settle_seconds']),p['settle_seconds'])
    eligible=(age>=threshold) & ~blink
    mask=(phase=='calibration')&eligible
    x,y=[],[]
    skipped_targets=[]
    target_ids=np.array([r['target_id'] for r in rows])
    for tid in sorted({r['target_id'] for r in rows if r['phase']=='calibration'}):
        m=mask & (target_ids==tid)
        if m.sum()<3:
            skipped_targets.append(int(tid))
            continue
        x.append(np.median(filtered[m],axis=0));y.append(np.median(target[m],axis=0))
    model=fit_model(x,y,p['ridge_alpha'],p.get('interactions',True))
    model.update(geometry=c['geometry'],processing=p, rpr_baseline=center,rpr_sigma=spread,calibration_targets_skipped=skipped_targets)
    emit_json(run/'calibration.json',model)
    uncorrected=predict(model,filtered)
    gain=np.ones(5); offset=np.zeros(5)
    corrected=filtered.copy()
    corrections={}
    remount_phases=sorted(ph for ph in set(phase) if ph=='remount_test' or ph.startswith('remount_test_'))
    for ph in remount_phases:
        adaptation=ph.replace('remount_test','adaptation')
        adapt=(phase==adaptation)&eligible
        if adapt.any():
            if adapt.sum()<100: raise ValueError('Insufficient adaptation samples')
            # Uses sensor moments, no target coordinates; comparable gaze distributions are assumed.
            pre,post=filtered[mask],filtered[adapt]
            gain=np.clip(pre.std(axis=0)/np.maximum(post.std(axis=0),.1),.5,2.)
            offset=pre.mean(axis=0)-gain*post.mean(axis=0)
            corrected[phase==ph]=filtered[phase==ph]*gain+offset
            corrections[ph]=dict(gain=gain.tolist(),offset=offset.tolist())
    predictions=predict(model,corrected)
    # Hold last estimated gaze during rejected events, including raw timing effects.
    for i in range(1,len(rows)):
        if gate[i]: predictions[i]=predictions[i-1]
    err=angular_error(target,predictions,c['geometry'])
    before_err=angular_error(target,uncorrected,c['geometry'])
    evalphases=['test',*remount_phases]+(['shape_test'] if 'shape_test' in phase else [])
    evalmask=np.isin(phase,evalphases)
    emit_csv(run/'processed_features.csv',['time','phase','event_rejected',*[f'feature{i}' for i in range(5)]],
              [[r['time'],r['phase'],int(blink[i]),*corrected[i]] for i,r in enumerate(rows)])
    emit_csv(run/'sensor_stream.csv',['time',*SENSORS],[[r['time'],*raw[i]] for i,r in enumerate(rows)])
    emit_csv(run/'timed_session.csv',['time','target_x','target_y','pred_x','pred_y',*SENSORS],
              [[r['time'],*target[i],*predictions[i],*raw[i]] for i,r in enumerate(rows) if evalmask[i]])
    emit_csv(run/'sample_metrics.csv',['time','phase','target_id','eligible','event_rejected','error_deg','uncorrected_error_deg'],
              [[r['time'],r['phase'],r['target_id'],int(eligible[i]),int(blink[i]),err[i],before_err[i]]
               for i,r in enumerate(rows) if evalmask[i]])
    trial_rows=[]
    for ph in evalphases:
        for tid in sorted({r['target_id'] for r in rows if r['phase']==ph}):
            ix=(phase==ph) & (target_ids==tid) & eligible
            if not ix.any(): continue
            inside=np.linalg.norm(predictions[ix]-target[ix],axis=1)<=c['protocol']['hit_radius_px']
            # Hit means >= half eligible samples within a fixed circular region; explicit criterion.
            hit=int(inside.mean()>=c['protocol']['hit_fraction'])
            trial_rows.append([int(tid),ph,*target[ix][0],hit,0])
    emit_csv(run/('target_responsiveness.csv' if 'shape_test' in phase else 'responsiveness.csv'),['target_id','label','target_x','target_y','hit','false_entries'],trial_rows)
    dt=np.diff([r['time'] for r in rows])
    summary=dict(schema_version=1,
                 correction=dict(method='guided-distribution sensor moment matching', gain=gain.tolist(),offset=offset.tolist(),remounts=corrections),
                 timing=dict(samples=len(rows),achieved_hz=float((len(rows)-1)/(rows[-1]['time']-rows[0]['time'])),
                             interval_p95_ms=float(np.quantile(dt,.95)*1000),
                             acquisition_p95_us=float(np.quantile([r['acquisition_us'] for r in rows],.95)),
                             missed_deadlines=int(rows[-1]['missed']),tx_dropped=int(rows[-1]['tx_dropped'])),
                 event_rejected_samples=int(blink.sum()),
                 prediction_clipping='none; errors include off-screen predictions',
                 responsiveness='one active circular target; false_entries=0 because no distractor regions exist',
                 phases={})
    for ph in evalphases:
        m=phase==ph
        if m.any(): summary['phases'][ph]=dict(all_samples=stats(err[m]),settled_non_event=stats(err[m&eligible]),
                                               uncorrected_settled=stats(before_err[m&eligible]))
    emit_json(run/'summary.json',summary)
    if details:
        return summary,dict(model=model,raw=raw,target=target,filtered=filtered,corrected=corrected,
                            predictions=predictions,errors=err,uncorrected_errors=before_err,eligible=eligible,
                            blink=blink,phase=phase,target_ids=target_ids,calibration_x=np.asarray(x),calibration_y=np.asarray(y))
    return summary
