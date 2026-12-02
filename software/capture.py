from bisect import bisect_right
import csv
from pathlib import Path
import queue
import threading
import time
from pipeline import RAW_HEADER, plan, write_json
from protocol import Clock, decode


def capture(config, out, port, remount=False):
    import serial
    import tkinter as tk
    out=Path(out)
    if out.exists(): raise FileExistsError('Choose a new run directory; captures are never overwritten')
    # Open device and verify firmware before creating output or displaying targets.
    device=serial.Serial(port,921600,timeout=.1,write_timeout=1)
    hello=None
    try:
        device.write(b'STOP\n');time.sleep(.2);device.reset_input_buffer();device.write(b'HELLO\n')
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            line=device.readline().decode('ascii',errors='replace').strip()
            if line.startswith('#CAPGAZE,1,teensy32,'):hello=line;break
        if hello is None: raise RuntimeError('No supported firmware handshake. Flash system/firmware first.')
        window=tk.Tk();window.title('CapGaze acquisition: look at the dot; Escape aborts')
        window.attributes('-fullscreen',True)
        canvas=tk.Canvas(window,bg='#161b22',highlightthickness=0);canvas.pack(fill='both',expand=True)
        window.update()
        width,height=canvas.winfo_width(),canvas.winfo_height()
        if (width,height)!=(config['geometry']['width_px'],config['geometry']['height_px']):
            window.destroy()
            raise ValueError(f'Display is {width}x{height}; configure that resolution and measured physical dimensions before capture')
        out.mkdir(parents=True)
        write_json(out/'config.json',config)
        schedule=plan(config,remount=remount)
        write_json(out/'targets.json',schedule)
        data=queue.Queue(maxsize=20000)
        stop=threading.Event()
        dropped=[0]
        def reader():
            try:
                while not stop.is_set():
                    line=device.readline()
                    if line:
                        try:data.put_nowait((time.monotonic(),line))
                        except queue.Full:dropped[0]+=1
            except Exception as exc:
                data.put((time.monotonic(),exc))
        thread=threading.Thread(target=reader,daemon=True)
        active=[True]
        window.bind('<Escape>',lambda _:active.__setitem__(0,False))
        window.protocol('WM_DELETE_WINDOW',lambda:active.__setitem__(0,False))
        clock=Clock();invalid=0;count=0;complete=False;failure=None
        history=[];history_times=[];event_index=-1
        start=time.monotonic()
        device.write(f'START {config["sample_rate_hz"]}\n'.encode())
        thread.start()
        def target_position(event, age):
            glide = event.get('glide', 0.)
            if glide <= 0:
                return event['target_x'], event['target_y']
            fraction = min(max(age / glide, 0.), 1.)
            x = event['from_x'] + fraction * (event['target_x'] - event['from_x'])
            y = event['from_y'] + fraction * (event['target_y'] - event['from_y'])
            return x, y

        dot=None
        try:
            with (out/'raw.csv').open('w',newline='') as f,(out/'serial.txt').open('wb') as wire:
                writer=csv.writer(f);writer.writerow(RAW_HEADER)
                wire.write((hello+'\n').encode())
                while active[0]:
                    now=time.monotonic();elapsed=now-start
                    if elapsed>=schedule[-1]['end']:complete=True;break
                    desired=bisect_right([e['start'] for e in schedule],elapsed)-1
                    if desired!=event_index:
                        event_index=desired;e=schedule[event_index]
                        canvas.delete('all')
                        x,y=target_position(e, 0.)
                        dot=canvas.create_oval(x-10,y-10,x+10,y+10,fill='white',outline='')
                        canvas.create_text(20,25,anchor='w',fill='white',text=('Remove and reseat glasses now; then look at the dot' if e['phase']=='remount_pause' else f'{e["phase"]} — look at the dot; Esc aborts'))
                        window.update()
                        # Host presentation estimate, not hardware vsync or eye ground truth.
                        presented=time.monotonic();history.append(e);history_times.append(presented)
                    event_age = time.monotonic() - history_times[-1]
                    x,y=target_position(history[-1],event_age)
                    canvas.coords(dot,x-10,y-10,x+10,y+10)
                    window.update()
                    for _ in range(2000):
                        try:received,line=data.get_nowait()
                        except queue.Empty:break
                        if isinstance(line,Exception):raise line
                        wire.write(line)
                        if not line.startswith(b'D,'):continue
                        try:frame=decode(line)
                        except (ValueError,UnicodeError):invalid+=1;continue
                        t=clock.update(frame)
                        which=bisect_right(history_times,received)-1
                        if which<0:continue
                        target=history[which]
                        target_age=received-history_times[which]
                        target_x,target_y=target_position(target,target_age)
                        writer.writerow([t,frame.seq,frame.device_us,*frame.sensors,frame.rpr_seq,
                                         frame.rpr_off,frame.rpr_on,frame.acquisition_us,frame.missed,
                                         frame.tx_dropped,frame.flags,received-start,target['phase'],
                                         target['target_id'],target_x,target_y,target_age])
                        count+=1
                    time.sleep(.001)
        except Exception as exc:
            failure=str(exc)
            raise
        finally:
            stop.set()
            try:device.write(b'STOP\n')
            except Exception:pass
            thread.join(timeout=1)
            window.destroy()
            write_json(out/'session.json',dict(schema_version=1,source='serial_hardware',firmware=hello,
                       port=port,complete=complete,error=failure,samples=count,invalid_lines=invalid,
                       host_queue_dropped=dropped[0],
                       target_alignment='host receive time and Tk update estimate; USB/display latency uncorrected',
                       display_events=[dict(host_seconds=t-start,**e) for t,e in zip(history_times,history)]))
        if not complete:raise RuntimeError('Capture aborted; partial raw files retained; no automatic fitting')
        if dropped[0] or invalid:raise RuntimeError('Capture has corrupt/dropped host frames; inspect session.json before processing')
    finally:
        device.close()
    return out
