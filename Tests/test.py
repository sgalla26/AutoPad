import sys, subprocess, tempfile, pathlib
root=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from relay import packet
with tempfile.TemporaryDirectory() as d:
    exe=d+'/tests'
    subprocess.run(['g++','-std=c++17','-Wall','-Wextra',str(root/'Tests/decoders.cpp'),'-o',exe],check=True)
    frame=packet(1+4096+16384,(-32000,4200,0,32767))
    subprocess.run([exe],input=b'noise'+frame[:-1]+bytes([frame[-1]^1])+frame,check=True)
with tempfile.TemporaryDirectory() as d:
    exe=d+'/ps4'
    subprocess.run(['g++','-std=c++17','-Wall','-Wextra',str(root/'Tests/ps4.cpp'),'-o',exe],check=True)
    subprocess.run([exe],check=True)
import relay, os, pty, threading, time, select, contextlib, io
g=relay.Gamepad.__new__(relay.Gamepad)
g.sony=True;g.fd=123;g.touch=None;g.axes=[]
def keymap(*args):
    buf=bytearray(96)
    for b in (308,305):buf[b//8]|=1<<(b%8)
    return buf
relay.ioctl=keymap
assert g.report()==packet(6)
g.sony=False
assert g.report()==packet(10)
g.sony=True;g.name='Wireless Controller';g.path='test';g.close=lambda:None
relay.discover=lambda _:g
master,slave=pty.openpty()
log=io.StringIO()
def worker():
    try:relay.run(os.ttyname(slave),None)
    except (SystemExit,OSError):pass
with contextlib.redirect_stdout(log):
    t=threading.Thread(target=worker,daemon=True);t.start()
    assert select.select([master],[],[],2)[0]
    assert os.read(master,15)==packet(6)
    os.write(master,b'PAD3 switch=1 input=3\n')
    time.sleep(.1);os.close(master);t.join(2);os.close(slave)
assert 'Switch: streaming | S3 input: Fedora' in log.getvalue()
print('Sony and Xbox Linux mapping, serial relay and status passed')
