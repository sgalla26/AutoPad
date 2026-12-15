#!/usr/bin/env python3
"""AutoPad control panel: runs the relay and shows what it is doing.

Opens a page in your web browser (served only to this computer) showing the
controller, the board and the Switch 2 link, with live inputs. Python 3
standard library only; uses the same code as relay.py.

    python3 gui.py                     start and open the panel
    python3 gui.py --install-launcher  add "AutoPad" to the GNOME app grid
    python3 gui.py --no-browser        don't open a browser tab
"""
import argparse, glob, json, os, re, select, struct, sys, termios, threading, time, tty, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import relay  # noqa: E402

HOST, PORT = '127.0.0.1', 8765
SOURCES = ['nothing', 'Xbox Bluetooth', 'second board', 'your PC', 'USB on the board']


def by_id_names():
    """Map /dev/ttyACM0 -> friendly name from /dev/serial/by-id."""
    names = {}
    for link in glob.glob('/dev/serial/by-id/*'):
        try:
            names[os.path.realpath(link)] = os.path.basename(link)
        except OSError:
            pass
    return names


def list_ports():
    names = by_id_names()
    ports = []
    for p in sorted(glob.glob('/dev/ttyACM*') + glob.glob('/dev/ttyUSB*')):
        n = names.get(p, '')
        ports.append({'path': p, 'name': n, 'esp': 'Espressif' in n or '303a' in n.lower(),
                      'writable': os.access(p, os.W_OK)})
    return ports


def list_gamepads(skip=None):
    pads = []
    for node in sorted(glob.glob('/dev/input/event*'), key=lambda s: int(re.sub(r'\D', '', s) or 0)):
        if node == skip:
            continue
        try:
            g = relay.Gamepad(node)
        except (OSError, ValueError):
            continue
        pads.append({'path': node, 'name': g.name, 'sony': g.sony})
        g.close()
    return pads


class Engine(threading.Thread):
    """The relay loop from relay.py, plus status for the panel."""

    def __init__(self):
        super().__init__(daemon=True)
        self.lock = threading.Lock()
        self.running = True            # user wants the relay on
        self.port_choice = 'auto'
        self.pad_choice = 'auto'
        self.ports, self.pads = [], []
        self.serial = self.port = None
        self.port_error = ''
        self.port_target = None
        self.opened_at = 0.0
        self.board = None              # last PAD3 status: (switch, input) and time
        self.board_at = 0.0
        self.g = None
        self.pad_error = ''
        self.keys = 0
        self.axes = (0, 0, 0, 0)
        self.sent = 0
        self.log = []
        self.pending = b''
        self.quit = threading.Event()

    # ---- helpers ---------------------------------------------------------
    def note(self, text):
        with self.lock:
            self.log.append((time.strftime('%H:%M:%S'), text))
            del self.log[:-60]

    def close_serial(self, neutral=True):
        if self.serial is not None:
            if neutral:
                try:
                    os.write(self.serial, relay.packet())
                except OSError:
                    pass
            try:
                os.close(self.serial)
            except OSError:
                pass
            self.note(f'Closed {self.port}')
        self.serial = self.port = None
        self.board = None
        self.pending = b''

    def close_pad(self):
        if self.g:
            try:
                self.g.close()
            except OSError:
                pass
            self.g = None
        self.keys, self.axes = 0, (0, 0, 0, 0)

    def pick_port(self):
        if self.port_choice != 'auto':
            return self.port_choice, ''
        if not self.ports:
            return None, 'none'
        esp = [p for p in self.ports if p['esp']]
        if len(esp) == 1:
            return esp[0]['path'], ''
        acm = [p for p in self.ports if p['path'].startswith('/dev/ttyACM')]
        if len(acm) == 1:
            return acm[0]['path'], ''
        if len(self.ports) == 1:
            return self.ports[0]['path'], ''
        return None, 'several'

    def open_serial(self, path):
        try:
            fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except PermissionError:
            return 'permission'
        except OSError as e:
            return 'busy' if e.errno == 16 else f'error: {e.strerror}'
        try:
            tty.setraw(fd)
            a = termios.tcgetattr(fd)
            a[4] = a[5] = termios.B115200
            a[2] &= ~termios.HUPCL
            termios.tcsetattr(fd, termios.TCSANOW, a)
        except termios.error:
            os.close(fd)
            return 'not a serial port'
        self.serial, self.port, self.opened_at = fd, path, time.monotonic()
        self.board, self.pending = None, b''
        self.note(f'Opened {path}')
        return ''

    def read_board(self):
        while select.select([self.serial], [], [], 0)[0]:
            part = os.read(self.serial, 1024)
            if not part:
                raise OSError('board disconnected')
            self.pending = (self.pending + part)[-2048:]
            while b'\n' in self.pending:
                line, self.pending = self.pending.split(b'\n', 1)
                m = re.fullmatch(rb'PAD3 switch=([01]) input=([0-4])', line.strip())
                if m:
                    st = (m[1] == b'1', int(m[2]))
                    if st != self.board:
                        self.note('Board: Switch ' + ('connected' if st[0] else 'waiting')
                                  + ', using input from ' + SOURCES[st[1]])
                    self.board, self.board_at = st, time.monotonic()

    # ---- main loop -------------------------------------------------------
    def run(self):
        last_scan = last_find = 0.0
        while not self.quit.is_set():
            now = time.monotonic()
            if now - last_scan > 1.5:
                last_scan = now
                ports = list_ports()
                pads = list_gamepads(skip=self.g.path if self.g else None)
                if self.g:
                    pads.append({'path': self.g.path, 'name': self.g.name, 'sony': self.g.sony})
                    pads.sort(key=lambda p: int(re.sub(r'\D', '', p['path']) or 0))
                with self.lock:
                    self.ports, self.pads = ports, pads

            with self.lock:
                running, port_choice, pad_choice = self.running, self.port_choice, self.pad_choice

            if not running:
                self.close_serial()
                self.close_pad()
                time.sleep(0.1)
                continue

            # board
            if self.serial is not None and port_choice != 'auto' and self.port != port_choice:
                self.close_serial()
            if self.serial is None:
                path, why = self.pick_port()
                if path:
                    why = self.open_serial(path)
                    if why and why != self.port_error:
                        self.note(f'Cannot open {path}: {why}')
                with self.lock:
                    self.port_error = why
                    self.port_target = path
            if self.serial is not None:
                try:
                    self.read_board()
                except OSError:
                    self.note('Board unplugged')
                    self.close_serial(neutral=False)

            # controller
            if self.g and pad_choice != 'auto' and self.g.path != pad_choice:
                self.close_pad()
            if not self.g and now - last_find > 0.5:
                last_find = now
                try:
                    self.g = relay.discover(None if pad_choice == 'auto' else pad_choice)
                except OSError:
                    self.g = None
                if self.g:
                    self.note(f'Using controller: {self.g.name} ({self.g.path})')
            if self.g:
                try:
                    data = self.g.report()
                except OSError:
                    self.note(f'Controller disconnected: {self.g.name}')
                    self.close_pad()
                    data = relay.packet()
                k, *ax = struct.unpack('<Ihhhh', data[2:14])
                with self.lock:
                    self.keys, self.axes = k, tuple(ax)
                if self.serial is not None:
                    try:
                        os.write(self.serial, data)
                        self.sent += 1
                    except BlockingIOError:
                        pass
                    except OSError:
                        self.note('Board unplugged')
                        self.close_serial(neutral=False)
            time.sleep(0.008)
        self.close_serial()
        self.close_pad()

    # ---- what the panel shows --------------------------------------------
    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            board_fresh = self.board is not None and now - self.board_at < 2.0
            silent = self.serial is not None and not board_fresh and now - self.opened_at > 2.0
            pad = {'path': self.g.path, 'name': self.g.name, 'sony': self.g.sony} if self.g else None
            s = {
                'running': self.running, 'port_choice': self.port_choice, 'pad_choice': self.pad_choice,
                'ports': self.ports, 'pads': self.pads, 'port': self.port, 'pad': pad,
                'keys': self.keys, 'axes': self.axes, 'sent': self.sent,
                'log': self.log[-30:], 'user': os.environ.get('USER', 'your-user'),
            }
            stages, hints = [], []

            # 1. controller
            if not self.running:
                stages.append(('off', 'Controller', 'Relay stopped'))
            elif pad:
                stages.append(('ok', 'Controller', pad['name']))
            elif self.pad_choice != 'auto':
                stages.append(('err', 'Controller', 'Selected controller not available'))
                hints.append('The controller you picked is gone. Choose another one, or "Automatic".')
            else:
                stages.append(('err', 'Controller', 'No controller found'))
                hints.append('Turn your controller on, or pair it in GNOME Settings > Bluetooth. '
                                'PS4: hold SHARE + PS. PS5: hold Create + PS. Xbox: hold the pair button.')

            # 2. board on USB
            target = self.port_target or self.port_choice
            if not self.running:
                stages.append(('off', 'Board (USB)', 'Relay stopped'))
            elif self.serial is not None and not silent:
                stages.append(('ok', 'Board (USB)', self.port + (' - replying' if board_fresh else ' - opening')))
            elif self.serial is not None and silent:
                stages.append(('warn', 'Board (USB)', f'{self.port} is open but the board is not replying'))
                hints.append('The board is plugged in but silent. Tap RESET on the board while it is '
                                'connected to this PC (if it started without the PC it switches to another '
                                'mode). If that does not help, this may be the wrong port, or the board may '
                                'not have the V3 firmware - run: bash flash.sh')
            elif self.port_error == 'none':
                stages.append(('err', 'Board (USB)', 'No board detected'))
                hints.append("Plug the ESP32-S3's native USB port (often labelled USB, not UART/COM) "
                                'into this PC with a data cable, not a charge-only cable.')
            elif self.port_error == 'several':
                stages.append(('warn', 'Board (USB)', 'Several serial ports - pick one'))
                hints.append('More than one serial device is plugged in. Choose the board in the Board list.')
            elif self.port_error == 'permission':
                stages.append(('err', 'Board (USB)', f'No permission for {target}'))
                hints.append('Your user cannot use ' + str(target) + '. Quick fix (until unplugged): '
                                f'sudo setfacl -m u:{s["user"]}:rw {target}   Permanent fix: see README.txt '
                                'section 1.')
            elif self.port_error == 'busy':
                stages.append(('err', 'Board (USB)', f'{target} is in use'))
                hints.append('Another program is using the board: close relay.py, start.sh, a serial '
                                'monitor or flash.sh.')
            else:
                stages.append(('err', 'Board (USB)', f'{target}: {self.port_error or "not connected"}'))

            # 3. Switch 2
            if not self.running or self.serial is None or silent:
                stages.append(('off', 'Switch 2', 'Unknown until the board replies'))
            elif not board_fresh:
                stages.append(('off', 'Switch 2', 'Waiting for the board...'))
            elif not self.board[0]:
                stages.append(('warn', 'Switch 2', 'Not connected to the console'))
                hints.append('On the Switch 2 open Controllers > Change Grip/Order, then tap RESET on the '
                                'board. If it was paired before and the console is asleep, tap BOOT to wake it.')
            else:
                src = self.board[1]
                if src == 3:
                    stages.append(('ok', 'Switch 2', 'Connected - receiving your controller'))
                elif pad:
                    stages.append(('warn', 'Switch 2', f'Connected, but board is using {SOURCES[src]}'))
                    hints.append('The board is not getting data from this PC yet. If it stays like this, '
                                    'press Stop then Start.')
                else:
                    stages.append(('warn', 'Switch 2', 'Connected - no controller input'))
            s['stages'] = [{'level': a, 'title': b, 'text': c} for a, b, c in stages]
            if not self.running:
                hints = ['The relay is stopped. Press Start to send your controller to the Switch 2.']
            s['hints'] = hints
            s['ready'] = all(st[0] == 'ok' for st in stages)
            return s

    def command(self, c):
        with self.lock:
            if c.get('action') == 'start':
                self.running = True
            elif c.get('action') == 'stop':
                self.running = False
            if 'port' in c and isinstance(c['port'], str):
                self.port_choice = c['port']
            if 'pad' in c and isinstance(c['pad'], str):
                self.pad_choice = c['pad']


ENGINE = Engine()


class Handler(BaseHTTPRequestHandler):
    server_version = 'AutoPad'

    def log_message(self, *a):
        pass

    def local(self):
        return self.headers.get('Host', '') in (f'{HOST}:{PORT}', f'localhost:{PORT}')

    def send(self, code, body, ctype='application/json'):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.local():
            return self.send(403, 'forbidden', 'text/plain')
        if self.path == '/':
            return self.send(200, PAGE, 'text/html; charset=utf-8')
        if self.path == '/favicon.ico':
            return self.send(204, b'', 'image/x-icon')
        if self.path == '/api/state':
            return self.send(200, json.dumps(ENGINE.snapshot()))
        if self.path == '/api/stream':
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            try:
                while not ENGINE.quit.is_set():
                    self.wfile.write(b'data: ' + json.dumps(ENGINE.snapshot()).encode() + b'\n\n')
                    self.wfile.flush()
                    time.sleep(0.05)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        self.send(404, 'not found', 'text/plain')

    def do_POST(self):
        # The custom header blocks other websites from sending commands.
        if not self.local() or self.headers.get('X-AutoPad') != '1':
            return self.send(403, 'forbidden', 'text/plain')
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length', 0)), 4096)) or b'{}')
        except ValueError:
            return self.send(400, '{}')
        if self.path == '/api/cmd':
            ENGINE.command(body)
            return self.send(200, '{}')
        if self.path == '/api/quit':
            self.send(200, '{}')
            threading.Thread(target=shutdown, daemon=True).start()
            return
        self.send(404, '{}')


SERVER = None


def shutdown():
    ENGINE.quit.set()
    ENGINE.join(2)
    if SERVER:
        SERVER.shutdown()


def install_launcher():
    apps = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'applications'
    apps.mkdir(parents=True, exist_ok=True)
    f = apps / 'autopad.desktop'
    f.write_text(f"""[Desktop Entry]
Type=Application
Name=AutoPad
Comment=Send a controller from this PC to the Switch 2 through the ESP32-S3
Exec=python3 "{HERE / 'gui.py'}"
Icon=input-gaming
Terminal=false
Categories=Game;Utility;
""")
    print(f'Added {f}\nLook for "AutoPad" in the app grid. Move the folder? Run this again.')


def main():
    global SERVER
    ap = argparse.ArgumentParser(description='AutoPad control panel')
    ap.add_argument('--install-launcher', action='store_true', help='add AutoPad to the app grid')
    ap.add_argument('--no-browser', action='store_true', help="don't open a browser tab")
    opt = ap.parse_args()
    if opt.install_launcher:
        return install_launcher()
    url = f'http://{HOST}:{PORT}/'
    try:
        SERVER = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        print(f'AutoPad is already running. Opening {url}')
        webbrowser.open(url)
        return
    SERVER.daemon_threads = True
    ENGINE.start()
    print(f'AutoPad panel: {url}   (Quit button or Ctrl+C to stop)')
    if not opt.no_browser:
        threading.Timer(0.3, webbrowser.open, (url,)).start()
    try:
        SERVER.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        ENGINE.quit.set()
        ENGINE.join(2)


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>AutoPad</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#f6f5f2;--card:#fff;--ink:#1d1d1f;--mute:#6b6b70;--line:#e4e2dc;
--ok:#1f8a4c;--okbg:#e5f4ea;--warn:#b26a00;--warnbg:#fdf1dc;--err:#c62f2f;--errbg:#fbe6e6;--off:#9a9aa0;--offbg:#eeeeef;--acc:#e4002b}
@media (prefers-color-scheme:dark){:root{--bg:#161618;--card:#202023;--ink:#ececee;--mute:#9b9ba1;--line:#323236;
--okbg:#163522;--warnbg:#3a2a10;--errbg:#3d1a1a;--offbg:#2a2a2d;--ok:#4cc27e;--warn:#f0a53a;--err:#ff6b6b}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,"Cantarell","Segoe UI",sans-serif}
main{max-width:980px;margin:0 auto;padding:22px 20px 40px}
header{display:flex;align-items:center;gap:14px;margin-bottom:18px}
h1{font-size:22px;margin:0;letter-spacing:-.01em}h1 span{color:var(--acc)}
.sub{color:var(--mute);font-size:13px}.grow{flex:1}
button{font:inherit;border:1px solid var(--line);background:var(--card);color:var(--ink);padding:7px 14px;border-radius:8px;cursor:pointer}
button.primary{background:var(--acc);border-color:var(--acc);color:#fff}button:hover{filter:brightness(.96)}
select{font:inherit;flex:1;min-width:0;width:100%;padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);max-width:100%}
.chain{display:grid;grid-template-columns:1fr auto 1fr auto 1fr auto 1fr;align-items:stretch;gap:8px;margin-bottom:14px}
.stage{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;border-top:4px solid var(--off)}
.stage .t{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--mute);display:flex;align-items:center;gap:6px}
.stage .v{font-weight:600;margin-top:3px;word-break:break-word}
.dot{width:9px;height:9px;border-radius:50%;background:var(--off)}
.ok{border-top-color:var(--ok)}.ok .dot{background:var(--ok)}
.warn{border-top-color:var(--warn)}.warn .dot{background:var(--warn)}
.err{border-top-color:var(--err)}.err .dot{background:var(--err)}
.arrow{align-self:center;color:var(--mute);font-size:18px}
.hint{border-radius:12px;padding:12px 16px;margin-bottom:16px;background:var(--warnbg);border:1px solid var(--line)}
.hint.good{background:var(--okbg)}.hint b{display:block;margin-bottom:2px}
.hint code{background:rgba(127,127,127,.15);padding:1px 5px;border-radius:5px;font-size:13px;user-select:all}
.grid{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.card h2{font-size:14px;margin:0 0 10px;display:flex;justify-content:space-between;align-items:center;gap:8px}
.card h2 small{font-weight:400;color:var(--mute)}
.row{display:flex;gap:8px;align-items:center;margin-bottom:8px;flex-wrap:wrap}.row label{color:var(--mute);font-size:13px;min-width:78px}
.pad{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:16px;align-items:center;margin-top:6px}
.stick{width:110px;height:110px;border-radius:50%;border:2px solid var(--line);position:relative;margin:auto;background:var(--bg)}
.stick i{position:absolute;width:22px;height:22px;border-radius:50%;background:var(--mute);left:44px;top:44px;transition:background .1s}
.stick.on i{background:var(--acc)}.stick.click{border-color:var(--acc)}
.cap{text-align:center;font-size:12px;color:var(--mute);margin-top:6px}
.btns{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px}
.b{border:1px solid var(--line);border-radius:8px;padding:5px 2px;text-align:center;background:var(--bg);transition:all .06s}
.b .s{font-weight:700;font-size:14px}.b .p{min-height:15px;font-size:10.5px;color:var(--mute);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.b.on{background:var(--acc);border-color:var(--acc);color:#fff}.b.on .p{color:#ffe1e6}
.dpad{display:grid;grid-template-columns:repeat(3,34px);grid-template-rows:repeat(3,34px);gap:3px;margin:auto;width:max-content}
.dpad div{border-radius:6px;background:var(--bg);border:1px solid var(--line)}.dpad div.on{background:var(--acc);border-color:var(--acc)}
.log{overflow-wrap:anywhere;font:12px/1.5 ui-monospace,"Source Code Pro",monospace;max-height:230px;overflow:auto;color:var(--mute)}
.log div span{color:var(--ink)}
.muted{color:var(--mute);font-size:13px}
.lost{position:fixed;inset:0;background:rgba(0,0,0,.55);display:none;align-items:center;justify-content:center;color:#fff;font-size:18px;text-align:center;padding:20px}
@media (max-width:760px){.chain{grid-template-columns:1fr}.arrow{display:none}.grid{grid-template-columns:minmax(0,1fr)}}
</style></head><body><main>
<header><div><h1>Auto<span>Pad</span></h1><div class="sub">Controller → this PC → ESP32-S3 → Switch 2</div></div>
<div class="grow"></div><button id="toggle" class="primary">Stop</button><button id="quit">Quit</button></header>

<div class="chain" id="chain"></div>
<div class="hint" id="hint"></div>

<div class="grid">
 <div class="card"><h2>What the Switch 2 receives <small id="pname"></small></h2>
  <div class="pad">
   <div><div class="stick" id="ls"><i></i></div><div class="cap">Left stick</div></div>
   <div><div class="btns" id="btns"></div></div>
   <div><div class="stick" id="rs"><i></i></div><div class="cap">Right stick</div></div>
  </div>
  <div style="display:flex;gap:16px;align-items:center;margin-top:14px">
   <div class="dpad" id="dpad"><div style="visibility:hidden"></div><div data-b="14"></div><div style="visibility:hidden"></div>
    <div data-b="17"></div><div style="visibility:hidden"></div><div data-b="15"></div>
    <div style="visibility:hidden"></div><div data-b="16"></div><div style="visibility:hidden"></div></div>
   <div class="muted">Big letters are the Switch buttons; small text is the button on your controller.
   Buttons match by position (PlayStation Circle and Xbox B are Switch A).</div>
  </div>
 </div>
 <div>
  <div class="card" style="margin-bottom:14px"><h2>Setup</h2>
   <div class="row"><label for="padsel">Controller</label><select id="padsel"></select></div>
   <div class="row"><label for="portsel">Board</label><select id="portsel"></select></div>
   <div class="muted" id="stats"></div>
  </div>
  <div class="card"><h2>Activity</h2><div class="log" id="log"></div></div>
 </div>
</div>
</main>
<div class="lost" id="lost">AutoPad has stopped.<br><span style="font-size:14px;opacity:.8">Start it again from the app grid or with: python3 gui.py</span></div>
<script>
const SW=['B','A','Y','X','L','R','ZL','ZR','−','+','L3','R3','Home','Capture'];
const PS=['Cross','Circle','Square','Triangle','L1','R1','L2','R2','Share/Create','Options','L3','R3','PS','Touchpad'];
const XB=['A','B','X','Y','LB','RB','LT','RT','View','Menu','LS','RS','Guide','Share'];
const ORDER=[3,1,2,0,4,5,6,7,8,9,12,13];  // X A Y B / L R ZL ZR / - + Home Capture
const $=id=>document.getElementById(id);
$('btns').innerHTML=ORDER.map(i=>`<div class="b" data-b="${i}"><div class="s">${SW[i]}</div><div class="p" data-p="${i}"></div></div>`).join('');
let state=null,quitting=false;
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function post(url,body){return fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-AutoPad':'1'},body:JSON.stringify(body||{})})}
$('toggle').onclick=()=>post('/api/cmd',{action:state&&state.running?'stop':'start'});
$('quit').onclick=()=>{if(confirm('Quit AutoPad? The controller stops reaching the Switch 2.')){quitting=true;post('/api/quit')}};
$('padsel').onchange=e=>post('/api/cmd',{pad:e.target.value});
$('portsel').onchange=e=>post('/api/cmd',{port:e.target.value});
function fillSelect(sel,items,choice,auto){
  const opts=[['auto',auto]].concat(items);
  if(choice!=='auto'&&!items.some(o=>o[0]===choice))opts.push([choice,choice+' (not connected)']);
  const html=opts.map(o=>`<option value="${esc(o[0])}">${esc(o[1])}</option>`).join('');
  if(sel.dataset.h!==html){sel.innerHTML=html;sel.dataset.h=html}
  if(document.activeElement!==sel)sel.value=choice;
}
function stick(el,x,y,click){
  const r=44,px=x/32767*r,py=-y/32767*r;
  el.querySelector('i').style.transform=`translate(${px}px,${py}px)`;
  el.classList.toggle('on',Math.hypot(x,y)>2400);el.classList.toggle('click',click);
}
function linkify(t){return esc(t).replace(/(sudo setfacl[^ ]* -m \S+ \S+|bash flash\.sh)/g,'<code>$1</code>')}
function render(s){
  state=s;
  $('toggle').textContent=s.running?'Stop':'Start';$('toggle').className=s.running?'':'primary';
  const ar='<div class="arrow">→</div>';
  const pc={level:s.running?'ok':'off',title:'This PC',text:s.running?'Relay running':'Relay stopped'};
  const st=[s.stages[0],pc,s.stages[1],s.stages[2]];
  $('chain').innerHTML=st.map(x=>`<div class="stage ${x.level}"><div class="t"><span class="dot"></span>${esc(x.title)}</div><div class="v">${esc(x.text)}</div></div>`).join(ar);
  const h=$('hint');
  if(s.ready){h.className='hint good';h.innerHTML='<b>Everything is connected.</b>Your controller is reaching the Switch 2. Press a button to check.'}
  else{h.className='hint';h.innerHTML='<b>What to do next</b>'+(s.hints.length?s.hints:['Waiting…']).map(x=>'<div style="margin-top:4px">'+linkify(x)+'</div>').join('')}
  fillSelect($('padsel'),s.pads.map(p=>[p.path,`${p.name} (${p.path.replace('/dev/input/','')})`]),s.pad_choice,'Automatic (PlayStation first)');
  fillSelect($('portsel'),s.ports.map(p=>[p.path,p.path+(p.name?' – '+p.name.replace(/^usb-/,'').replace(/-if\d+$/,''):'')+(p.writable?'':' (no permission)')]),s.port_choice,'Automatic');
  const labels=s.pad?(s.pad.sony?PS:XB):XB;
  document.querySelectorAll('[data-p]').forEach(e=>e.textContent=s.pad?labels[+e.dataset.p]:'');
  $('pname').textContent=s.pad?s.pad.name:'no controller';
  document.querySelectorAll('[data-b]').forEach(e=>e.classList.toggle('on',!!(s.keys&(1<<+e.dataset.b))));
  const [x,y,rx,ry]=s.axes;stick($('ls'),x,y,!!(s.keys&1024));stick($('rs'),rx,ry,!!(s.keys&2048));
  $('stats').textContent=s.port?`Sending on ${s.port} · ${s.sent.toLocaleString()} updates sent`:'';
  const lg=$('log'),atEnd=lg.scrollTop+lg.clientHeight>=lg.scrollHeight-4;
  const html=s.log.map(([t,m])=>`<div>${t} <span>${esc(m)}</span></div>`).join('')||'<div>Nothing yet.</div>';
  if(lg.dataset.h!==html){lg.innerHTML=html;lg.dataset.h=html;if(atEnd)lg.scrollTop=lg.scrollHeight}
}
const es=new EventSource('/api/stream');
es.onmessage=e=>{$('lost').style.display='none';render(JSON.parse(e.data))};
es.onerror=()=>{$('lost').style.display='flex';if(quitting)es.close()};
</script></body></html>
"""

if __name__ == '__main__':
    main()
