#!/usr/bin/env python3
"""Fedora/Linux evdev gamepad to ESP32-S3. Python 3 standard library only."""
import select, re, argparse, fcntl, glob, os, struct, termios, time, tty

def ioctl(fd, cmd, size):
    buf = bytearray(size)
    fcntl.ioctl(fd, 0x80004500 | (size << 16) | cmd, buf, True)
    return buf

def bit(buf, k):
    return bool(buf[k//8] & (1 << (k % 8)))

def packet(keys=0, axes=(0,0,0,0)):
    payload = struct.pack('<Ihhhh',keys,*axes)
    crc=0
    for b in payload:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ (7 if crc & 128 else 0)) & 255
    return b'\xa5\x5a'+payload+bytes([crc])

def parent(path):
    return os.path.dirname(os.path.realpath('/sys/class/input/'+os.path.basename(os.path.realpath(path))+'/device'))

class Gamepad:
    def __init__(self,path):
        self.fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK)
        try:
            keys=ioctl(self.fd,0x21,96)
            if not bit(keys,304) or not bit(keys,305):
                raise ValueError('no gamepad face buttons')
            self.name=ioctl(self.fd,6,128).split(b'\0')[0].decode(errors='replace')
            self.path=path
            self.sony=struct.unpack('4H',ioctl(self.fd,2,8))[1]==0x054c or 'Wireless Controller' in self.name
            self.touch=None
            # Linux exports the touchpad as a separate device. Only use its click
            # if it shares the same physical HID parent as this Sony gamepad.
            if self.sony:
                for t in glob.glob('/dev/input/event*'):
                    if t==path or parent(t)!=parent(path):continue
                    try:
                        with open('/sys/class/input/'+os.path.basename(t)+'/device/name') as f:
                            if 'touchpad' in f.read().lower():
                                self.touch=os.open(t,os.O_RDONLY|os.O_NONBLOCK);break
                    except OSError:pass
            caps=ioctl(self.fd,0x23,8)
            self.axes=[a for a in [0,1,2,3,4,5,9,10,16,17] if bit(caps,a)]
        except BaseException:
            os.close(self.fd)
            raise

    def close(self):
        os.close(self.fd)
        if self.touch is not None:os.close(self.touch)

    def report(self):
        keys=ioctl(self.fd,0x18,96)
        # Sony maps Square to BTN_WEST, Xbox maps X to BTN_X (BTN_NORTH).
        buttons=[304,305,307,308,310,311,312,313,314,315,317,318,316,704,544,547,545,546]
        if self.sony:buttons[2:4]=[308,307]
        k=sum(1<<i for i,b in enumerate(buttons) if bit(keys,b))
        if self.touch is not None:
            try:
                if bit(ioctl(self.touch,0x18,96),272):k|=8192
            except OSError:
                os.close(self.touch);self.touch=None
        if bit(keys,167):k|=8192
        values={a:struct.unpack('6i',ioctl(self.fd,0x40+a,24))[:3] for a in self.axes}
        def val(a):
            n,lo,hi=values.get(a,(0,-1,1))
            if hi<=lo:return 0
            return min(32767,max(-32767,round(65534*(n-lo)/(hi-lo))-32767))
        x,y=val(16),val(17)
        if x<0:k|=131072
        if x>0:k|=32768
        if y<0:k|=16384
        if y>0:k|=65536
        rx,ry=(3,4) if 3 in values and 4 in values else (2,5)
        for a,mask in [(2,64),(5,128),(10,64),(9,128)]:
            if a in values and a not in (rx,ry) and val(a)>-26000:k|=mask
        return packet(k,(val(0),-val(1),val(rx),-val(ry)))

def discover(path):
    def rank(node):
        try:
            with open('/sys/class/input/'+os.path.basename(node)+'/device/name') as f:
                name=f.read()
                return (not any(t in name for t in ('Wireless Controller','DualSense','DualShock')),node)
        except OSError:return True,node
    for node in ([path] if path else sorted(glob.glob('/dev/input/event*'),key=rank)):
        try:return Gamepad(node)
        except (OSError,ValueError):continue
    return None

def run(port,path):
    serial=os.open(port,os.O_RDWR|os.O_NOCTTY|os.O_NONBLOCK)
    try:fcntl.ioctl(serial,termios.TIOCEXCL)  # one relay per board
    except OSError:pass
    tty.setraw(serial)
    attrs=termios.tcgetattr(serial)
    attrs[4]=attrs[5]=termios.B115200
    attrs[2]&=~termios.HUPCL
    termios.tcsetattr(serial,termios.TCSANOW,attrs)
    print('Relay ready. Connect a controller to Linux. Ctrl+C stops.')
    g=None
    history=None
    pending=b''
    print('Pair your controller in GNOME Settings > Bluetooth if it is not connected yet.',flush=True)
    try:
        while True:
            if select.select([serial],[],[],0)[0]:
                part=os.read(serial,1024)
                if not part:raise SystemExit('Board disconnected. Reconnect and rerun.')
                pending=(pending+part)[-2048:]
                while b'\n' in pending:
                    line,pending=pending.split(b'\n',1)
                    found=re.fullmatch(rb'PAD3 switch=([01]) input=([0-4])',line.strip())
                    if found and line!=history:
                        history=line
                        print('Switch:', 'streaming' if found[1]==b'1' else 'waiting',
                            '| S3 input:', ['idle','Xbox BLE','Classic board','Fedora','USB'][int(found[2])],flush=True)
            if not g:
                g=discover(path)
                if not g:
                    time.sleep(.5)
                    continue
                print('Using',g.name,g.path,flush=True)
                previous=0
            try:data=g.report()
            except OSError:
                print('Disconnected. Waiting for the next controller.')
                g.close()
                g=None
                os.write(serial,packet())
                continue
            keys=int.from_bytes(data[2:6],'little')
            if keys and keys!=previous:
                labels='B A Y X L R ZL ZR Minus Plus L3 R3 Home Capture Up Right Down Left'.split()
                print('Buttons:', ' '.join(x for j,x in enumerate(labels) if keys&(1<<j)),flush=True)
            previous=keys
            try:os.write(serial,data)
            except BlockingIOError:pass
            time.sleep(.008)
    finally:
        if g:g.close()
        try:os.write(serial,packet())
        except OSError:pass
        os.close(serial)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('port',nargs='?',default=None)
    parser.add_argument('--device',help='choose /dev/input/eventN explicitly')
    opt=parser.parse_args()
    if not opt.port:
        ports=sorted(glob.glob('/dev/ttyACM*'))
        if len(ports)!=1:raise SystemExit('Connect S3 native USB and specify its port: python3 relay.py /dev/ttyACM0')
        opt.port=ports[0]
    try:run(opt.port,opt.device)
    except KeyboardInterrupt:pass
    except OSError as e:raise SystemExit(str(e))
