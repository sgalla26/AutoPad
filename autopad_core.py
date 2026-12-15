"""Shared AutoPad relay engine used by gui.py (web panel) and autopad_app.py
(desktop app). It runs the same loop as relay.py and reports its status."""
import fcntl, glob, os, re, select, struct, termios, threading, time, tty

import relay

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
            fcntl.ioctl(fd, termios.TIOCEXCL)
        except OSError:
            pass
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
                                f'sudo setfacl -m u:{s["user"]}:rw {target}   Permanent fix: see the README '
                                '(Serial port permissions).')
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
