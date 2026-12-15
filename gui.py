#!/usr/bin/env python3
"""AutoPad control panel: runs the relay and shows what it is doing.

Opens a page in your web browser (served only to this computer) showing the
controller, the board and the Switch 2 link, with live inputs. Python 3
standard library only; uses the same code as relay.py.

    python3 gui.py                     start and open the panel
    python3 gui.py --install-launcher  add "AutoPad" to the GNOME app grid
    python3 gui.py --no-browser        don't open a browser tab
"""
import argparse, json, os, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from autopad_core import Engine  # noqa: E402

HOST, PORT = '127.0.0.1', 8765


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
    data = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share'))
    icon, png = 'input-gaming', HERE / 'packaging' / 'autopad.png'
    if png.exists():
        dest = data / 'icons/hicolor/256x256/apps/autopad.png'
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(png.read_bytes())
        icon = 'autopad'
    apps = data / 'applications'
    apps.mkdir(parents=True, exist_ok=True)
    f = apps / 'autopad-web.desktop'
    f.write_text(f"""[Desktop Entry]
Type=Application
Name=AutoPad (web panel)
Comment=Send a controller from this PC to the Switch 2 through the ESP32-S3
Exec=python3 "{HERE / 'gui.py'}"
Icon={icon}
Terminal=false
Categories=Game;Utility;
""")
    print(f'Added {f}\nLook for "AutoPad (web panel)" in the app grid. Move the folder? Run this again.')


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
