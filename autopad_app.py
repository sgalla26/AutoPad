#!/usr/bin/env python3
"""AutoPad desktop app: the same control panel as gui.py, in its own window.

Normally run as AutoPad-x86_64.AppImage (double-click it). From source:
    python3 autopad_app.py        (needs PySide6: pip install --user pyside6-essentials)
"""
import os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from autopad_core import Engine  # noqa: E402

from PySide6.QtCore import QLockFile, QPointF, QRectF, Qt, QTimer, QDir  # noqa: E402
from PySide6.QtGui import QAction, QColor, QGuiApplication, QIcon, QPainter, QPen  # noqa: E402
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,  # noqa: E402
                               QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QSizePolicy, QToolButton, QVBoxLayout, QWidget)

APP_NAME = 'AutoPad'
BASE = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
ICON = BASE / 'packaging' / 'autopad.png'
SW = ['B', 'A', 'Y', 'X', 'L', 'R', 'ZL', 'ZR', '−', '+', 'L3', 'R3', 'Home', 'Capture']
PS = ['Cross', 'Circle', 'Square', 'Triangle', 'L1', 'R1', 'L2', 'R2', 'Share', 'Options', 'L3', 'R3', 'PS', 'Touchpad']
XB = ['A', 'B', 'X', 'Y', 'LB', 'RB', 'LT', 'RT', 'View', 'Menu', 'LS', 'RS', 'Guide', 'Share']
ORDER = [3, 1, 2, 0, 4, 5, 6, 7, 8, 9, 12, 13]   # X A Y B / L R ZL ZR / - + Home Capture

LIGHT = dict(bg='#f6f5f2', card='#ffffff', ink='#1d1d1f', mute='#6b6b70', line='#e4e2dc', well='#f6f5f2',
             ok='#1f8a4c', okbg='#e5f4ea', warn='#b26a00', warnbg='#fdf1dc', err='#c62f2f', off='#9a9aa0',
             acc='#e4002b')
DARK = dict(bg='#161618', card='#202023', ink='#ececee', mute='#9b9ba1', line='#323236', well='#161618',
            ok='#4cc27e', okbg='#163522', warn='#f0a53a', warnbg='#3a2a10', err='#ff6b6b', off='#77777d',
            acc='#e4002b')


def is_dark():
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:
        return False


class PadView(QWidget):
    """Live picture of what the Switch 2 receives."""

    def __init__(self, colors):
        super().__init__()
        self.c = colors
        self.keys, self.axes, self.labels = 0, (0, 0, 0, 0), None
        self.setMinimumSize(520, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_state(self, keys, axes, labels):
        if (keys, axes, labels) != (self.keys, self.axes, self.labels):
            self.keys, self.axes, self.labels = keys, axes, labels
            self.update()

    def on(self, bit):
        return bool(self.keys & (1 << bit))

    def stick(self, p, cx, cy, r, x, y, click, caption):
        c = self.c
        p.setPen(QPen(QColor(c['acc'] if click else c['line']), 2))
        p.setBrush(QColor(c['well']))
        p.drawEllipse(QPointF(cx, cy), r, r)
        moved = (x * x + y * y) ** 0.5 > 2400
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c['acc'] if moved else c['mute']))
        p.drawEllipse(QPointF(cx + x / 32767 * (r - 12), cy - y / 32767 * (r - 12)), 11, 11)
        p.setPen(QColor(c['mute']))
        f = p.font(); f.setPointSizeF(9); p.setFont(f)
        p.drawText(QRectF(cx - r, cy + r + 4, 2 * r, 18), Qt.AlignCenter, caption)

    def paintEvent(self, _):
        c = self.c
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        r = 54
        top = 8
        self.stick(p, r + 4, top + r, r, self.axes[0], self.axes[1], self.on(10), 'Left stick')
        self.stick(p, w - r - 4, top + r, r, self.axes[2], self.axes[3], self.on(11), 'Right stick')

        # face / shoulder / system buttons, 4 x 3
        gx0, gx1 = 2 * r + 24, w - 2 * r - 24
        cw = (gx1 - gx0 - 18) / 4
        ch = 44
        for n, bit in enumerate(ORDER):
            x = gx0 + (n % 4) * (cw + 6)
            y = top + (n // 4) * (ch + 6)
            lit = self.on(bit)
            p.setPen(QPen(QColor(c['acc'] if lit else c['line']), 1))
            p.setBrush(QColor(c['acc'] if lit else c['well']))
            p.drawRoundedRect(QRectF(x, y, cw, ch), 8, 8)
            f = p.font(); f.setPointSizeF(10.5); f.setBold(True); p.setFont(f)
            p.setPen(QColor('#ffffff' if lit else c['ink']))
            sub = self.labels[bit] if self.labels else ''
            p.drawText(QRectF(x, y + (3 if sub else 0), cw, ch - (18 if sub else 0)), Qt.AlignCenter, SW[bit])
            if sub:
                f.setBold(False); f.setPointSizeF(7.5); p.setFont(f)
                p.setPen(QColor('#ffe1e6' if lit else c['mute']))
                p.drawText(QRectF(x + 2, y + ch - 19, cw - 4, 16), Qt.AlignCenter, sub)

        # D-pad
        s, g = 32, 3
        ox, oy = 20, top + 3 * (ch + 6) + 26
        for bit, (col, row) in {14: (1, 0), 17: (0, 1), 15: (2, 1), 16: (1, 2)}.items():
            lit = self.on(bit)
            p.setPen(QPen(QColor(c['acc'] if lit else c['line']), 1))
            p.setBrush(QColor(c['acc'] if lit else c['well']))
            p.drawRoundedRect(QRectF(ox + col * (s + g), oy + row * (s + g), s, s), 6, 6)
        f = p.font(); f.setBold(False); f.setPointSizeF(9); p.setFont(f)
        p.setPen(QColor(c['mute']))
        p.drawText(QRectF(ox + 3 * (s + g) + 18, oy, w - ox - 3 * (s + g) - 22, 3 * (s + g)),
                   Qt.AlignVCenter | Qt.TextWordWrap,
                   'Big letters are the Switch buttons; small text is the button on your controller. '
                   'Buttons match by position (PlayStation Circle and Xbox B are Switch A).')
        p.end()


class Stage(QFrame):
    def __init__(self, title):
        super().__init__()
        self.setObjectName('stage')
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(2)
        self.name = title.upper()
        self.title = QLabel('●&nbsp; ' + self.name)
        self.title.setObjectName('stageTitle')
        self.text = QLabel('…')
        self.text.setObjectName('stageText')
        self.text.setWordWrap(True)
        lay.addWidget(self.title)
        lay.addWidget(self.text)
        lay.addStretch()
        self.level = None

    def set(self, level, text, c):
        self.text.setText(text)
        if level != self.level:
            self.level = level
            col = c[level] if level in c else c['off']
            self.setStyleSheet(f'#stage{{border-top:4px solid {col};}} #stageTitle{{color:{c["mute"]};}}')
            self.title.setText(f'<span style="color:{col}">●</span>&nbsp; {self.name}')


class Window(QMainWindow):
    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.c = DARK if is_dark() else LIGHT
        c = self.c
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(str(ICON)) if ICON.exists() else QIcon.fromTheme('input-gaming'))
        self.resize(1040, 720)
        self.setStyleSheet(f"""
            QMainWindow, #root {{ background:{c['bg']}; }}
            QLabel {{ color:{c['ink']}; }}
            #card, #stage {{ background:{c['card']}; border:1px solid {c['line']}; border-radius:12px; }}
            #stageText {{ font-weight:600; font-size:10.5pt; }}
            #stageTitle {{ font-size:8pt; letter-spacing:1px; }}
            #h1 {{ font-size:17pt; font-weight:700; }}
            #sub, #muted {{ color:{c['mute']}; }}
            #cardTitle {{ font-weight:700; }}
            #hint {{ border-radius:12px; padding:12px 16px; border:1px solid {c['line']}; }}
            QPushButton, QToolButton {{ background:{c['card']}; color:{c['ink']}; border:1px solid {c['line']};
                border-radius:8px; padding:6px 14px; }}
            QPushButton#primary {{ background:{c['acc']}; border-color:{c['acc']}; color:white; }}
            QComboBox {{ background:{c['card']}; color:{c['ink']}; border:1px solid {c['line']}; border-radius:8px;
                padding:5px 8px; }}
            QComboBox QAbstractItemView {{ background:{c['card']}; color:{c['ink']};
                selection-background-color:{c['acc']}; }}
            QPlainTextEdit {{ background:{c['card']}; color:{c['mute']}; border:none;
                font-family:monospace; font-size:9pt; }}
            QMenu {{ background:{c['card']}; color:{c['ink']}; border:1px solid {c['line']}; }}
            QMenu::item:selected {{ background:{c['acc']}; color:white; }}
        """)

        root = QWidget(); root.setObjectName('root')
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(22, 18, 22, 18)
        outer.setSpacing(12)

        # header
        head = QHBoxLayout()
        titles = QVBoxLayout(); titles.setSpacing(0)
        h1 = QLabel(f'Auto<span style="color:{c["acc"]}">Pad</span>'); h1.setObjectName('h1')
        sub = QLabel('Controller → this PC → ESP32-S3 → Switch 2'); sub.setObjectName('sub')
        titles.addWidget(h1); titles.addWidget(sub)
        head.addLayout(titles); head.addStretch()
        self.toggle = QPushButton('Stop'); self.toggle.clicked.connect(self.on_toggle)
        more = QToolButton(); more.setText('⋯'); more.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(more)
        act = QAction('Add AutoPad to the app grid', self); act.triggered.connect(self.install_launcher)
        menu.addAction(act)
        act = QAction('About AutoPad', self); act.triggered.connect(self.about)
        menu.addAction(act)
        more.setMenu(menu)
        head.addWidget(self.toggle); head.addWidget(more)
        outer.addLayout(head)

        # chain
        chain = QHBoxLayout(); chain.setSpacing(8)
        self.stages = []
        for i, t in enumerate(['Controller', 'This PC', 'Board (USB)', 'Switch 2']):
            if i:
                arrow = QLabel('→'); arrow.setObjectName('muted'); chain.addWidget(arrow)
            st = Stage(t); st.setMinimumHeight(78); self.stages.append(st); chain.addWidget(st, 1)
        outer.addLayout(chain)

        self.hint = QLabel(); self.hint.setObjectName('hint'); self.hint.setWordWrap(True)
        self.hint.setTextInteractionFlags(Qt.TextSelectableByMouse)
        outer.addWidget(self.hint)

        # body
        body = QHBoxLayout(); body.setSpacing(14)
        left = self.card()
        ll = left.layout()
        row = QHBoxLayout()
        t = QLabel('What the Switch 2 receives'); t.setObjectName('cardTitle')
        self.pname = QLabel(''); self.pname.setObjectName('muted')
        row.addWidget(t); row.addStretch(); row.addWidget(self.pname)
        ll.addLayout(row)
        self.pad = PadView(c); ll.addWidget(self.pad, 1)
        body.addWidget(left, 3)

        right = QVBoxLayout(); right.setSpacing(14)
        setup = self.card()
        sl = setup.layout()
        t = QLabel('Setup'); t.setObjectName('cardTitle'); sl.addWidget(t)
        grid = QGridLayout(); grid.setHorizontalSpacing(10); grid.setVerticalSpacing(8)
        self.padsel, self.portsel = QComboBox(), QComboBox()
        for cb in (self.padsel, self.portsel):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(18)
        lab = QLabel('Controller'); lab.setObjectName('muted'); grid.addWidget(lab, 0, 0); grid.addWidget(self.padsel, 0, 1)
        lab = QLabel('Board'); lab.setObjectName('muted'); grid.addWidget(lab, 1, 0); grid.addWidget(self.portsel, 1, 1)
        grid.setColumnStretch(1, 1)
        sl.addLayout(grid)
        self.stats = QLabel(''); self.stats.setObjectName('muted'); sl.addWidget(self.stats)
        self.padsel.activated.connect(lambda _: self.engine.command({'pad': self.padsel.currentData()}))
        self.portsel.activated.connect(lambda _: self.engine.command({'port': self.portsel.currentData()}))
        right.addWidget(setup)

        logcard = self.card()
        t = QLabel('Activity'); t.setObjectName('cardTitle'); logcard.layout().addWidget(t)
        self.log = QPlainTextEdit(); self.log.setReadOnly(True)
        logcard.layout().addWidget(self.log, 1)
        right.addWidget(logcard, 1)
        body.addLayout(right, 2)
        outer.addLayout(body, 1)

        self.last_log = None
        self.combo_cache = {}
        self.timer = QTimer(self); self.timer.timeout.connect(self.refresh); self.timer.start(40)
        self.refresh()

    def card(self):
        f = QFrame(); f.setObjectName('card')
        lay = QVBoxLayout(f); lay.setContentsMargins(16, 14, 16, 14); lay.setSpacing(8)
        return f

    def fill(self, combo, items, choice, auto):
        opts = [('auto', auto)] + items
        if choice != 'auto' and not any(v == choice for v, _ in items):
            opts.append((choice, choice + ' (not connected)'))
        if self.combo_cache.get(id(combo)) != opts and not combo.view().isVisible():
            self.combo_cache[id(combo)] = opts
            combo.blockSignals(True)
            combo.clear()
            for v, label in opts:
                combo.addItem(label, v)
            combo.blockSignals(False)
        i = combo.findData(choice)
        if i >= 0 and combo.currentIndex() != i and not combo.view().isVisible():
            combo.setCurrentIndex(i)

    def refresh(self):
        s = self.engine.snapshot()
        c = self.c
        self.toggle.setText('Stop' if s['running'] else 'Start')
        self.toggle.setObjectName('' if s['running'] else 'primary')
        self.toggle.style().unpolish(self.toggle); self.toggle.style().polish(self.toggle)

        pc = ('ok', 'Relay running') if s['running'] else ('off', 'Relay stopped')
        stages = [s['stages'][0], {'level': pc[0], 'text': pc[1]}, s['stages'][1], s['stages'][2]]
        for w, st in zip(self.stages, stages):
            w.set(st['level'], st['text'], c)

        if s['ready']:
            html = '<b>Everything is connected.</b><br>Your controller is reaching the Switch 2. Press a button to check.'
            bg = c['okbg']
        else:
            items = s['hints'] or ['Waiting…']
            html = '<b>What to do next</b>' + ''.join(f'<p style="margin:4px 0 0 0">{esc(h)}</p>' for h in items)
            bg = c['warnbg']
        if self.hint.text() != html:
            self.hint.setText(html)
            self.hint.setStyleSheet(f'background:{bg};')

        self.fill(self.padsel, [(p['path'], f"{p['name']} ({p['path'].replace('/dev/input/', '')})") for p in s['pads']],
                  s['pad_choice'], 'Automatic (PlayStation first)')
        ports = []
        for p in s['ports']:
            name = p['name'].removeprefix('usb-')
            name = name.rsplit('-if', 1)[0] if '-if' in name else name
            ports.append((p['path'], p['path'] + (f' – {name}' if name else '') + ('' if p['writable'] else ' (no permission)')))
        self.fill(self.portsel, ports, s['port_choice'], 'Automatic')

        pad = s['pad']
        self.pname.setText(pad['name'] if pad else 'no controller')
        self.pad.set_state(s['keys'], tuple(s['axes']), (PS if pad['sony'] else XB) if pad else None)
        self.stats.setText(f"Sending on {s['port']} · {s['sent']:,} updates sent" if s['port'] else '')

        if s['log'] != self.last_log:
            self.last_log = s['log']
            bar = self.log.verticalScrollBar()
            at_end = bar.value() >= bar.maximum() - 4
            self.log.setPlainText('\n'.join(f'{t}  {m}' for t, m in s['log']) or 'Nothing yet.')
            if at_end:
                bar.setValue(bar.maximum())

    def on_toggle(self):
        running = self.engine.snapshot()['running']
        self.engine.command({'action': 'stop' if running else 'start'})

    def install_launcher(self):
        data = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share'))
        if os.environ.get('APPIMAGE'):
            exe = f'"{os.environ["APPIMAGE"]}"'
        else:
            exe = f'python3 "{Path(__file__).resolve()}"'
        icon = 'input-gaming'
        if ICON.exists():
            dest = data / 'icons/hicolor/256x256/apps/autopad.png'
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(ICON.read_bytes())
            icon = 'autopad'
        apps = data / 'applications'
        apps.mkdir(parents=True, exist_ok=True)
        (apps / 'autopad.desktop').write_text(
            '[Desktop Entry]\nType=Application\nName=AutoPad\n'
            'Comment=Send a controller from this PC to the Switch 2 through the ESP32-S3\n'
            f'Exec={exe}\nIcon={icon}\nTerminal=false\nCategories=Game;Utility;\nStartupWMClass=autopad\n')
        QMessageBox.information(self, APP_NAME, 'AutoPad is now in the app grid.\n\n'
                                'If you move the project folder, choose this again.')

    def about(self):
        QMessageBox.about(self, 'About AutoPad',
                          '<b>AutoPad</b><br>Sends a controller paired to this PC to a Switch 2 '
                          'through an ESP32-S3.<br><br>Closing this window stops the relay.')

    def closeEvent(self, e):
        self.timer.stop()
        self.engine.quit.set()
        self.engine.join(2)
        e.accept()


def esc(t):
    return str(t).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def main():
    QApplication.setApplicationName(APP_NAME)
    QApplication.setDesktopFileName('autopad')
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    f = app.font(); f.setPointSizeF(max(f.pointSizeF(), 10)); app.setFont(f)
    lock = QLockFile(QDir.tempPath() + f'/autopad-{os.getuid()}.lock')
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.information(None, APP_NAME, 'AutoPad is already open.')
        return 0
    engine = Engine()
    engine.start()
    w = Window(engine)
    w.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
