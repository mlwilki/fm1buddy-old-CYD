#!/usr/bin/env python3
# Drive the CYD-S3 over its USB serial port (the console in src/s3/main.cpp), for development:
#
#   tools/s3.py shot out.bmp     the screen, as a .bmp
#   tools/s3.py tap X Y          touch it at X, Y (screen pixels: 320x240 on the 2.8", 480x320 on the 3.5" and 4")
#   tools/s3.py drag X1 Y1 X2 Y2 slide a finger from X1, Y1 to X2, Y2 (to scroll)
#   tools/s3.py log              print its log on the SD card (from when it was the USB host)
#   tools/s3.py cat PATH         print a file on the SD card (fm1buddy/installs/3.txt); ls [PATH] lists a folder
#   tools/s3.py host [SCRIPT]    restart it as the USB host for 40 s (then it's back here): to test that. SCRIPT runs
#                                meanwhile, as the console can't: "tap X Y", "drag X1 Y1 X2 Y2" and "wait MS" between ';'
#   tools/s3.py disk             restart it as a USB disk for this computer: prints where its SD card is mounted
#   tools/s3.py eject            eject that disk: it comes back here by itself (waits for its serial port)
#   tools/s3.py touch [SECS]     print the touch panel's own readings for SECS (10) s, and their range: run a finger
#                                along the edges to see how far it reaches
#   tools/s3.py usbmidi          restart it as a USB MIDI device for this computer (Settings > On a computer)
#   tools/s3.py serial           and back: sends it the SysEx that brings the serial port back (needs python-rtmidi)
#
# Needs pyserial (PlatformIO has it: ~/.platformio/penv/bin/python tools/s3.py ...). The port: $PORT, or the first
# /dev/cu.usbmodem* or /dev/ttyACM*.
import glob, os, struct, sys, time
import serial

def port():
    p = os.environ.get('PORT') or (glob.glob('/dev/cu.usbmodem*') + glob.glob('/dev/ttyACM*') + glob.glob('/dev/ttyUSB*') + [None])[0]
    if not p:
        sys.exit('no serial port: plug the CYD in, or set PORT')
    s = serial.Serial()
    s.port = p
    s.baudrate = 115200
    s.timeout = 0.5
    s.dtr = False
    s.rts = False
    s.open()
    if 'ttyUSB' in p:
        # CH340 pulses DTR/RTS on open() in Linux, rebooting the ESP32 (~1.7s to ready)
        end = time.time() + 3.5
        buf = bytearray()
        while time.time() < end:
            chunk = s.read(1024)
            if chunk:
                buf.extend(chunk)
                if b'fm1buddy: up in' in buf or b'boot: on screen' in buf:
                    time.sleep(0.15)
                    break
    return s

def bmp(path, w, h, px):
    row = w * 3
    with open(path, 'wb') as f:
        f.write(b'BM' + struct.pack('<IHHIIiiHHIIiiII', 54 + row * h, 0, 0, 54, 40, w, h, 1, 24, 0, row * h, 0, 0, 0, 0))
        for y in range(h - 1, -1, -1):
            for x in range(w):
                c = px[(y * w + x) * 2] | px[(y * w + x) * 2 + 1] << 8
                f.write(bytes(((c & 0x1F) << 3, ((c >> 5) & 0x3F) << 2, (c >> 11) << 3)))

def read_exact(s, total, timeout=25.0):
    buf = bytearray()
    end = time.time() + timeout
    while len(buf) < total and time.time() < end:
        chunk = s.read(min(4096, total - len(buf)))
        if chunk:
            buf.extend(chunk)
    return bytes(buf)

def shot_on(s, path):
    s.reset_input_buffer()
    s.write(b'shot\n')
    s.flush()
    end = time.time() + 5
    while time.time() < end:
        line = s.readline().decode('utf-8', 'replace').strip()
        if line.startswith('SHOT '):
            w, h = map(int, line.split()[1:3])
            px = read_exact(s, w * h * 2, timeout=25.0)
            if len(px) != w * h * 2:
                sys.exit(f'the screen came part way ({len(px)}/{w*h*2})')
            bmp(path, w, h, px)
            print(path)
            return
    sys.exit('no answer')

def shot(path):
    s = port()
    shot_on(s, path)

def seq(steps):
    s = port()
    for step in [x.strip() for x in steps.split(';') if x.strip()]:
        parts = step.split()
        cmd = parts[0]
        if cmd == 'tap' and len(parts) == 3:
            s.write(b'tap %d %d\n' % (int(parts[1]), int(parts[2])))
            s.flush()
            time.sleep(0.35)
        elif cmd == 'drag' and len(parts) == 5:
            s.write(b'drag %d %d %d %d\n' % tuple(map(int, parts[1:5])))
            s.flush()
            time.sleep(0.6)
        elif cmd == 'wait' and len(parts) == 2:
            time.sleep(int(parts[1]) / 1000.0)
        elif cmd == 'shot' and len(parts) == 2:
            shot_on(s, parts[1])
        else:
            s.write(step.encode() + b'\n')
            s.flush()
            time.sleep(0.4)
            d = s.read(4096)
            if d:
                sys.stdout.write(d.decode('utf-8', 'replace'))

def drag(x1, y1, x2, y2):
    s = port()
    s.write(b'drag %d %d %d %d\n' % (x1, y1, x2, y2))
    time.sleep(0.6)

def tap(x, y):
    s = port()
    s.write(b'tap %d %d\n' % (x, y))
    s.flush()
    time.sleep(0.3)  # it goes out before the port closes

def command(line, secs):
    s = port()
    s.write(line.encode() + b'\n')
    s.flush()
    end = time.time() + secs
    while time.time() < end:
        try:
            d = s.read(4096)
        except serial.SerialException:
            break
        if d:
            sys.stdout.write(d.decode('utf-8', 'replace'))

TO_SERIAL = [0xF0, 0x7D, 0x66, 0x6D, 0x31, 0x62, 0x01, 0xF7]  # computer_s3.cpp

def to_serial():
    try:
        import rtmidi
    except ImportError:
        sys.exit('needs python-rtmidi: pip install python-rtmidi')
    out = rtmidi.MidiOut()
    ports = out.get_ports()
    i = next((k for k, p in enumerate(ports) if 'fm1buddy' in p.lower() and 'bluetooth' not in p.lower()), None)
    if i is None:
        sys.exit('no fm1buddy USB MIDI port (is it in USB MIDI mode, on this computer?)')
    out.open_port(i)
    out.send_message(TO_SERIAL)
    time.sleep(0.3)
    out.close_port()
    if not wait_serial(10):  # it restarts: wait for its serial port
        sys.exit('it didn\'t come back as a serial port')

def mounted():
    """where its SD card is mounted (a volume with a fm1buddy folder), or None"""
    for v in glob.glob('/Volumes/*') + glob.glob('/media/*/*') + glob.glob('/run/media/*/*'):
        if os.path.isdir(os.path.join(v, 'fm1buddy')):
            return v
    return None

def wait_serial(secs):
    for _ in range(int(secs * 5)):
        time.sleep(0.2)
        if glob.glob('/dev/cu.usbmodem*') + glob.glob('/dev/ttyACM*'):
            return True
    return False

def disk():
    command('disk', 0.5)
    for _ in range(150):
        time.sleep(0.2)
        v = mounted()
        if v:
            print(v)
            return
    sys.exit('its SD card didn\'t show up as a disk')

def eject():
    v = mounted()
    if not v:
        sys.exit('its SD card isn\'t mounted')
    import subprocess
    cmd = ['diskutil', 'eject', v] if sys.platform == 'darwin' else ['umount', v]
    for _ in range(15):  # (macOS's Spotlight can hold a just-mounted disk for a few seconds)
        if subprocess.run(cmd, capture_output=True).returncode == 0:
            break
        time.sleep(1)
    else:
        sys.exit('it didn\'t eject: ' + ' '.join(cmd))
    if not wait_serial(20):
        sys.exit('it didn\'t come back as a serial port')

if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['shot'] and len(a) == 2:
        shot(a[1])
    elif a[:1] == ['tap'] and len(a) == 3:
        tap(int(a[1]), int(a[2]))
    elif a[:1] == ['drag'] and len(a) == 5:
        drag(*map(int, a[1:]))
    elif a == ['log']:
        command('log', 2)
    elif a[:1] == ['cat'] and len(a) == 2:
        command('cat ' + a[1], 3)
    elif a[:1] == ['ls'] and len(a) <= 2:
        command(' '.join(a), 1)
    elif a[:1] == ['host'] and len(a) <= 2:
        command(' '.join(['host'] + a[1:2]), 0.5)
    elif a == ['disk']:
        disk()
    elif a == ['eject']:
        eject()
    elif a[:1] == ['touch'] and len(a) <= 2:
        n = int(a[1]) if len(a) == 2 else 10
        command('touch %d' % n, n + 1)
    elif a == ['treg'] or (a[:1] == ['tset'] and len(a) == 3):
        command(' '.join(a), 1)
    elif a == ['usbmidi']:
        command('usbmidi', 0.5)
    elif a == ['serial']:
        to_serial()
    elif a[:1] == ['panel'] and len(a) <= 2:
        command(' '.join(a), 1)
    elif a[:1] == ['seq'] and len(a) == 2:
        seq(a[1])
    else:
        sys.exit('tools/s3.py shot FILE | tap X Y | drag X1 Y1 X2 Y2 | seq CMDS | log | cat PATH | ls [PATH] | host [SCRIPT] | disk | eject | touch [SECS] | usbmidi | serial | panel [ARG]')
