import html, hmac, ipaddress, json, os, secrets, socket, sqlite3, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import local_cache
import recording_scheduler
import recording_consent
import remote_security

# B18: the remote API answers with redacted text; without the one boundary it
# must not start at all.
import safe_io

# V11: one random token per process, embedded only in the served remote page.
# Mutating requests must present it, so a stray LAN page cannot drive the app.
_CSRF_TOKEN = secrets.token_urlsafe(24)
_LOCAL_IPS = ('127.0.0.1', '::1', '')
# V13: sentinel meaning "a PIN is configured but the vault cannot decrypt it".
# It must never be mistaken for an intentionally empty (no-auth) PIN.
_VAULT_UNAVAILABLE = object()
_PIN_VAULT_FAILED = False
_PIN_WARNED = False


def _redact(value):
    return safe_io.redact(value)

try:
    from PyQt5.QtCore import QSettings
except Exception:  # Qt is optional for headless/test imports
    QSettings = None

HTML_PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>🦎 GaGGo 420 Remote</title><style>
*{box-sizing:border-box}body{background:#040806;color:#f0fdf4;font-family:-apple-system,Segoe UI,sans-serif;margin:0;padding:12px}
.hdr{background:linear-gradient(135deg,#031108,#0d3b1e,#240938);border:1px solid #22c55e;border-radius:14px;padding:12px;text-align:center;margin-bottom:10px}
h1{color:#4ade80;margin:0;font-size:20px}#now{color:#a7f3d0;font-size:12px;margin-top:4px;font-weight:bold}
.tabs{display:flex;gap:6px;margin-bottom:8px}.tab{flex:1;padding:9px 4px;background:#0b1910;color:#86efac;border:1px solid #14532d;border-radius:10px;font-weight:bold;font-size:12px}
.tab.act{background:#22c55e;color:#03150a;border-color:#bbf7d0}
input{width:100%;padding:10px 12px;border-radius:10px;border:1px solid #22c55e;background:#0a170f;color:#fff;font-size:14px;margin-bottom:8px}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-bottom:10px}
button{background:#112619;color:#dcfce7;border:1px solid #22c55e;border-radius:10px;padding:11px 6px;font-size:13px;font-weight:bold}
button:active{background:#22c55e;color:#03150a}.purp{background:#581c87;border-color:#d8b4fe;color:#faf5ff}.green{background:#15803d;color:#fff}
#epg{color:#fcd34d;font-size:11px;margin-top:4px;min-height:14px}
.bar{height:5px;background:#0b1910;border-radius:3px;margin-top:6px;overflow:hidden}#barfill{height:100%;width:0;background:linear-gradient(90deg,#22c55e,#a3e635);transition:width .5s}
.volrow{display:flex;align-items:center;gap:8px;margin-bottom:10px;background:#0b1910;border:1px solid #14532d;border-radius:10px;padding:8px 10px}
input[type=range]{flex:1;padding:0;margin:0;accent-color:#22c55e;background:transparent;border:none}#vollbl{min-width:38px;text-align:right;color:#86efac;font-size:12px;font-weight:bold}
.favgrid{display:grid;grid-template-columns:repeat(3,1fr);gap:5px;margin-bottom:10px}
.favgrid button{padding:7px 4px;font-size:11px}
#list{max-height:52vh;overflow-y:auto;border:1px solid #14532d;border-radius:12px;background:#060e09}
.row{padding:11px 12px;border-bottom:1px solid #0d1f14;display:flex;justify-content:space-between;align-items:center;font-size:13px}
.row:active{background:#15803d}.grp{color:#86efac;font-size:11px}
</style></head><body>
<div class="hdr"><h1>🦎 GaGGo 420 Remote</h1><div id="now">Ansluten till PC Studio</div><div id="live" style="color:#a3e635;font-size:11px;margin-top:5px;">Laddar status...</div><div id="epg"></div><div class="bar"><div id="barfill"></div></div></div>
<input id="pin" type="password" placeholder="🔒 PIN (endast om du satt en)" autocomplete="off" style="font-size:12px;padding:8px 10px;">
<div class="volrow"><span style="color:#86efac;font-size:12px;">🔊</span><input id="vol" type="range" min="0" max="100" value="80" oninput="document.getElementById('vollbl').textContent=this.value+'%'"><span id="vollbl">80%</span><button style="padding:6px 10px;font-size:11px;" onclick="cmd('vol',document.getElementById('vol').value)">Sätt</button></div>
<div id="favs" class="favgrid"></div>
<div class="grid">
<button onclick="cmd('prev')">⏮ Prev</button><button class="green" onclick="cmd('next')">⏭ Next</button>
<button class="purp" onclick="cmd('random')">🎲 Random</button><button onclick="cmd('fav')">★ Fav</button>
<button onclick="cmd('voldown')">🔉 Vol -</button><button onclick="cmd('volup')">🔊 Vol +</button>
<button onclick="cmd('mute')">🔇 Mute</button><button onclick="cmd('fs')">🖥 Full</button>
<button onclick="cmd('record')">⏺ Rec</button><button onclick="cmd('snapshot')">📸 Snap</button>
<button onclick="cmd('theme')">🎨 Tema</button><button onclick="cmd('guide')">📅 Guide</button>
<button onclick="cmd('search')">🔍 Sök</button><button onclick="cmd('focus')">🎯 Fokus</button>
<button class="purp" onclick="cmd('ambient')">🌙 Ambient</button><button class="purp" onclick="cmd('roulette')">🎲 Roulette</button>
<button onclick="cmd('mini')">🪟 Mini</button><button onclick="cmd('osd')">🔆 OSD</button>
<button onclick="cmd('sleep:15')">😴 15m</button><button onclick="cmd('sleep:30')">😴 30m</button>
<button onclick="cmd('resume')">⏱ Fortsätt</button><button onclick="cmd('sleep:5')">😴 5m</button>
<button onclick="cmd('swap')">🔄 Byt A/B</button><button onclick="cmd('sendb')">🅱 Skicka B</button>
<button onclick="cmd('osd')">🔆 OSD</button><button onclick="cmd('recents')">🕘 Senaste</button>
<button onclick="cmd('health')">📡 Health</button><button onclick="cmd('recordings')">📼 Inspel.</button>
</div>
<div style="display:flex;gap:5px;margin-bottom:10px;">
<button style="flex:1;font-size:11px;padding:8px 2px;" onclick="cmd('macro',1)">⏺M1</button>
<button style="flex:1;font-size:11px;padding:8px 2px;" onclick="cmd('macro',2)">⏺M2</button>
<button style="flex:1;font-size:11px;padding:8px 2px;" onclick="cmd('macro',3)">⏺M3</button>
<button style="flex:1;font-size:11px;padding:8px 2px;" onclick="cmd('macro',4)">⏺M4</button>
<button style="flex:1;font-size:11px;padding:8px 2px;" onclick="cmd('macro',5)">⏺M5</button>
<button style="flex:1;font-size:11px;padding:8px 2px;" onclick="cmd('macro',6)">⏺M6</button>
<button style="flex:1;font-size:11px;padding:8px 2px;" onclick="cmd('macro',7)">⏺M7</button>
<button style="flex:1;font-size:11px;padding:8px 2px;" onclick="cmd('macro',8)">⏺M8</button>
<button style="flex:1;font-size:11px;padding:8px 2px;" onclick="cmd('macro',9)">⏺M9</button>
</div>
<div style="display:flex;gap:6px;margin-bottom:10px;">
<input id="zapnum" placeholder="Kanalnummer..." inputmode="numeric" style="margin-bottom:0;flex:1">
<button onclick="cmd('zap',document.getElementById('zapnum').value)" style="flex:0 0 78px;">⌨️ Zap</button>
</div>
<div class="tabs">
<button class="tab act" id="t_live" onclick="setTab('live')">📺 Live TV</button>
<button class="tab" id="t_fav" onclick="setTab('fav')">⭐ Favs</button>
<button class="tab" id="t_vod" onclick="setTab('vod')">🎬 Movies</button>
<button class="tab" id="t_rad" onclick="setTab('rad')">📻 Radio</button>
<button class="tab" id="t_epg" onclick="setTab('epg')">📅 Guide</button>
</div>
<div class="tabs" style="margin-bottom:8px;">
<button class="tab" id="t_macro" onclick="setTab('macro')">⏺ Makron</button>
<button class="tab" id="t_rec" onclick="setTab('rec')">📼 Inspelningar</button>
<button class="tab" id="t_hlt" onclick="setTab('hlt')">📡 Health</button>
<button class="tab" id="t_rules" onclick="setTab('rules')">🤖 Regler</button>
</div>
<input id="q" placeholder="🔍 Sök kanal, land, sport eller film..." oninput="loadList()">
<div id="list"></div>
<script>
let curTab='live';
function setTab(t){curTab=t;document.querySelectorAll('.tab').forEach(b=>b.classList.remove('act'));document.getElementById('t_'+t).classList.add('act');loadList();}
function authHeaders(){const p=document.getElementById('pin').value.trim();const h={'X-Gaggo-CSRF':'__CSRF_TOKEN__'};if(p)h['X-Gaggo-PIN']=p;return h;}
function authFetch(url,opts){opts=opts||{};opts.headers=Object.assign(authHeaders(),opts.headers||{});return fetch(url,opts);}
function postFields(fields){return authFetch('/cmd',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams(fields).toString()});}
function cmd(c,id=''){postFields({c:c,id:id}).then(r=>r.text()).then(t=>document.getElementById('now').innerText=t);}
function recordEpg(it){
  authFetch('/schedule',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams({channel:it.name,channel_key:it.channel_key,title:it.title,start:it.start,stop:it.stop}).toString()}).then(r=>r.text()).then(t=>document.getElementById('now').innerText=t);
}
function clearList(){const el=document.getElementById('list');el.innerHTML='';return el;}
function emptyList(txt){clearList().innerHTML='<div class="row">'+txt+'</div>';}
function row(title,sub,onclick,badge){
  const d=document.createElement('div');d.className='row';
  const box=document.createElement('div');const b=document.createElement('b');b.textContent=title;
  const g=document.createElement('div');g.className='grp';g.textContent=sub;
  box.appendChild(b);box.appendChild(g);d.appendChild(box);
  if(badge){const s=document.createElement('span');s.textContent=badge;d.appendChild(s);}
  if(onclick)d.onclick=onclick;
  document.getElementById('list').appendChild(d);
}
function loadList(){
  const q=document.getElementById('q').value;
  if(curTab==='macro'){
    authFetch('/macros').then(r=>r.json()).then(items=>{
      if(!items.length){emptyList('Inga makron sparade ännu');return;}
      clearList();items.forEach(it=>row(it.name,'Slot '+it.slot+' · '+it.steps+' steg',()=>cmd('macro',it.slot),'▶'));
    }).catch(function(){});return;
  }
  if(curTab==='rec'){
    authFetch('/recordings').then(r=>r.json()).then(items=>{
      if(!items.length){emptyList('Inga inspelningar ännu');return;}
      clearList();items.forEach(it=>row(it.title||it.name,(it.channel?it.channel+' · ':'')+it.when+' · '+Math.round(it.size/1048576)+' MB',null,'📼'));
    }).catch(function(){});return;
  }
  if(curTab==='hlt'){
    authFetch('/health').then(r=>r.json()).then(s=>{
      clearList();row('📊 Översikt','🟢 '+(s.good||0)+' friska · 🔴 '+(s.bad||0)+' opålitliga · ⏱ '+(s.avg_ms||0)+' ms',null,'');
      (s.worst||[]).forEach(w=>row(w.label,w.url.slice(0,70),null,''));
    }).catch(function(){});return;
  }
  if(curTab==='rules'){
    authFetch('/rules').then(r=>r.json()).then(items=>{
      if(!items.length){emptyList('Inga auto-record-regler');return;}
      clearList();items.forEach(it=>row('#'+it.id+' '+(it.keyword||it.genre||'alla'),(it.channel||'alla kanaler')+' · '+(it.days||'alla dagar'),null,it.enabled?'✅':'⏸'));
    }).catch(function(){});return;
  }
  if(curTab==='epg'){
    authFetch('/epg?q='+encodeURIComponent(q)).then(r=>r.json()).then(items=>{
      const el=document.getElementById('list'); el.innerHTML='';
      if(!items.length){el.innerHTML='<div class="row">Inga programträffar</div>';return;}
      items.forEach(it=>{
        const d=document.createElement('div'); d.className='row';
        const box=document.createElement('div'); const b=document.createElement('b'); b.textContent=it.title;
        const g=document.createElement('div'); g.className='grp'; g.textContent=it.name+' · '+it.when;
        box.appendChild(b); box.appendChild(g); d.appendChild(box);
        const rec=document.createElement('button'); rec.textContent='⏺'; rec.style.padding='6px 8px';
        rec.onclick=(e)=>{e.stopPropagation();recordEpg(it);}; d.appendChild(rec);
        el.appendChild(d);
      });
    }).catch(function(){}); return;
  }
  authFetch('/list?tab='+curTab+'&q='+encodeURIComponent(q)).then(r=>r.json()).then(items=>{
    const el=document.getElementById('list'); el.innerHTML='';
    items.forEach(it=>{
      const d=document.createElement('div'); d.className='row';
      const box=document.createElement('div'); const b=document.createElement('b'); b.textContent=it.name;
      const g=document.createElement('div'); g.className='grp'; g.textContent=it.group;
      box.appendChild(b); box.appendChild(g);
      const play=document.createElement('span'); play.textContent='▶';
      d.appendChild(box); d.appendChild(play);
      d.onclick=()=>cmd('play_'+curTab, it.id);
      el.appendChild(d);
    });
  });
}
loadList();
function pollNow(){
  authFetch('/now').then(r=>r.json()).then(s=>{
    var el=document.getElementById('live');
    el.textContent = s.channel ? ('▶ '+s.channel+(s.group?' · '+s.group:'')+(s.recording?' · ⏺ REC':'')) : '⏸ Inget spelas just nu';
    document.getElementById('epg').textContent = s.epg || '';
    document.getElementById('barfill').style.width = (s.progress||0)+'%';
    if(typeof s.volume==='number'){document.getElementById('vol').value=s.volume;document.getElementById('vollbl').textContent=s.volume+'%';}
  }).catch(function(){});
}
setInterval(pollNow,3000); pollNow();
function loadFavs(){
  authFetch('/list?tab=fav&q=').then(r=>r.json()).then(items=>{
    const el=document.getElementById('favs'); el.innerHTML='';
    if(!items.length){el.innerHTML='<span style="color:#86efac;font-size:11px;grid-column:1/-1;">⭐ Inga favoriter ännu — tryck ★ Fav</span>';return;}
    items.slice(0,9).forEach((it,i)=>{
      const b=document.createElement('button'); b.textContent=(i+1)+' '+it.name.slice(0,13);
      b.onclick=()=>cmd('play_fav',it.id); el.appendChild(b);
    });
  }).catch(function(){});
}
loadFavs(); setInterval(loadFavs,15000);
</script><div style="display:flex;gap:6px;margin-bottom:10px;flex-wrap:wrap;">
  <button onclick="quickFilter('')" style="flex:1;padding:8px;border-radius:8px;background:#16a34a;color:#000;font-weight:bold;border:none;">Alla</button>
  <button onclick="quickFilter('sweden')" style="flex:1;padding:8px;border-radius:8px;background:#0f2918;color:#86efac;border:1px solid #16a34a;">🇸🇪 SE</button>
  <button onclick="quickFilter('sport')" style="flex:1;padding:8px;border-radius:8px;background:#0f2918;color:#86efac;border:1px solid #16a34a;">⚽ Sport</button>
  <button onclick="quickFilter('movie')" style="flex:1;padding:8px;border-radius:8px;background:#0f2918;color:#86efac;border:1px solid #16a34a;">🎬 Film</button>
</div>
<script>function quickFilter(q){ const inp = document.getElementById('q'); if(inp){ inp.value=q; inp.dispatchEvent(new Event('input')); } }</script>
<div style="text-align:center;margin-top:6px;"><a href="/api" style="color:#86efac;font-size:11px;">📖 API & kommandon</a></div>
</body></html>"""

API_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>🦎 GaGGo API</title>
<style>body{background:#040806;color:#dcfce7;font-family:Segoe UI,sans-serif;padding:18px;max-width:820px;margin:auto}
h1{color:#4ade80}h2{color:#a3e635;font-size:16px}code{background:#0e2015;border:1px solid #1c6b3a;border-radius:6px;padding:2px 6px;color:#fcd34d}
li{margin:5px 0}a{color:#86efac}</style></head><body>
<h1>📖 GaGGo 420 Remote API</h1>
<p>Servern lyssnar som standard endast på <b>127.0.0.1:8420</b>. LAN-åtkomst kräver explicit aktivering i inställningarna. Inga externa tjänster används.</p>
<h2>Endpoints</h2>
<ul>
<li><code>GET /</code> — fjärrkontrollens webbgränssnitt</li>
<li><code>GET /list?tab=live|fav|vod|rad&amp;q=...</code> — sökbara listor som JSON</li>
<li><code>GET /epg?q=...</code> — sök kommande program i guiden (JSON)</li>
<li><code>POST /schedule</code> — schemalägg ett guideprogram (form-fält <code>channel</code>, <code>channel_key</code>, <code>title</code>, <code>start</code>, <code>stop</code>; <code>channel_key</code> måste komma från <code>/epg</code>; kräver CSRF-token från <code>/</code>)</li>
<li><code>GET /now</code> — live-status: kanal, grupp, EPG, REC, volym, progress, tema</li>
<li><code>POST /cmd</code> — skicka ett kommando (form-fält <code>c</code>/<code>id</code>, header <code>X-Gaggo-CSRF</code> + ev. <code>X-Gaggo-PIN</code>). GET finns kvar för lokala klienter.</li>
<li><code>GET /macros</code> — tillgängliga makron (slot, namn, antal steg) — V8</li>
<li><code>GET /recordings</code> — inspelningsbibliotekets metadata — V8</li>
<li><code>GET /health</code> — stream-hälsa: översikt + opålitliga URL:er — V8</li>
<li><code>GET /rules</code> — auto-record-regler och deras status — V8</li>
</ul>
<h2>Kommandon</h2>
<ul>
<li><code>play_live:&lt;id&gt;</code>, <code>play_fav:&lt;id&gt;</code>, <code>play_vod:&lt;id&gt;</code>, <code>play_rad:&lt;http(s)-url&gt;</code> — spela</li>
<li><code>next</code>, <code>prev</code>, <code>random</code>, <code>fav</code>, <code>resume</code> — navigering</li>
<li><code>mute</code>, <code>volup</code>, <code>voldown</code>, <code>vol:&lt;n&gt;</code> (0-100), <code>fs</code> — ljud & bild</li>
<li><code>record</code>, <code>snapshot</code>, <code>theme</code>, <code>guide</code>, <code>zap:&lt;nummer&gt;</code> — pro-funktioner</li>
<li><code>sleep:&lt;min&gt;</code> (1-240 min), <code>ambient</code>, <code>roulette</code> — timer / stämning / slump</li>
<li><code>search</code> — fokusera sökfältet på PC:t (palett, inställningar och A/B-jämförelse är lokala modaler)</li>
<li><code>macro:1..9</code> — spela upp ett sparat makro; <code>swap</code>, <code>health</code>, <code>recents</code>, <code>recordings</code>, <code>rules</code> — V8-paneler</li>
<li><code>healthcenter</code>, <code>timeline</code>, <code>notes</code>, <code>quickprofiles</code>, <code>diag</code>, <code>doctor</code>, <code>queue</code>, <code>proof</code> — state-only: markerar den lokala vyn i appen, öppnar ingen modal</li>
<li><code>quickprofile:1..8</code> — aktivera en lokal snabbprofil (samma scene-payload som på PC:t)</li>
</ul>
<h2>PIN-skydd (valfritt)</h2>
<p>Om ett PIN är sparat i den lokala credential-vaulten krävs det för <b>alla</b> endpoints utom <code>/</code>, <code>/api</code> och <code>/help</code>. V16: kan vaulten inte dekrypteras spärras åtkomsten (fail-closed) tills PIN:n sätts om lokalt; tomt PIN fortsatt betyder ingen autentisering. Skicka det hellre i headern <code>X-Gaggo-PIN: 1234</code> (eller <code>Authorization: Bearer 1234</code>) än i URL:en — PIN:n hamnar då inte i historik eller loggar. <code>?pin=</code> accepteras fortfarande för äldre bokmärken men är <b>deprekerat</b> (V12) — svaret innehåller <code>X-Gaggo-PIN-Deprecated</code>. Jämförelsen sker i konstant tid och felräknaren är per IP (V10), så en annan enhet kan inte spärra din telefon. Efter 6 felaktiga försök från samma IP svarar servern <code>429</code> med <code>Retry-After</code>. Lämnas PIN tomt fungerar fjärrkontrollen utan autentisering precis som tidigare.</p>
<p><a href="/">← Tillbaka till fjärrkontrollen</a></p>
</body></html>"""

# V10: loopback by default. LAN exposure is an explicit local opt-in
# (Settings → Fjärrkontroll → "Tillåt LAN") or GAGGO_REMOTE_LAN=1 for power
# users. Override the constant in tests/embeds if needed.
BIND_HOST = '127.0.0.1'


def _bind_host():
    """Resolve the effective bind address without ever opening an unknown port."""
    if os.environ.get('GAGGO_REMOTE_LAN') == '1':
        return '0.0.0.0'
    if QSettings is not None:
        try:
            if bool(QSettings('GaGGo', 'IPTVPro').value('remote_allow_lan', False)):
                return '0.0.0.0'
        except Exception:
            pass
    return BIND_HOST

# Only these commands may ever reach the GUI callback.
_CMD_PREFIXES = ('play_live:', 'play_fav:', 'play_vod:', 'play_rad:',
                 'zap:', 'sleep:', 'vol:', 'macro:', 'quickprofile:')
_CMD_EXACT = frozenset((
    'next', 'prev', 'random', 'fav', 'mute', 'volup', 'voldown', 'fs',
    'record', 'snapshot', 'theme', 'guide', 'search',
    'ambient', 'roulette', 'resume', 'mini', 'osd',
    # V8: remote can trigger safe macros and open the new local panels.
    'swap', 'health', 'recents', 'rules', 'recordings',
    # V11: compare is a local-only modal (P20); it must not be advertised here.
    'sendb',
    # V16: existing local panels, reachable without a new tab or socket.
    'healthcenter', 'timeline', 'notes', 'quickprofiles', 'diag',
))

# Per-IP rate limiting for /cmd (max 30 commands in a 10 second window).
_RATE_WINDOW = 10.0
_RATE_MAX = 30
_CMD_TIMES = {}
_CMD_LOCK = threading.Lock()


def _rate_limited(ip):
    now = time.monotonic()
    with _CMD_LOCK:
        recent = [t for t in _CMD_TIMES.get(ip, ()) if now - t < _RATE_WINDOW]
        if len(recent) >= _RATE_MAX:
            _CMD_TIMES[ip] = recent
            return True
        recent.append(now)
        _CMD_TIMES[ip] = recent
        if len(_CMD_TIMES) > 256:
            for key in list(_CMD_TIMES):
                if not _CMD_TIMES[key] or now - _CMD_TIMES[key][-1] >= _RATE_WINDOW:
                    del _CMD_TIMES[key]
        return False


def _legacy_pin():
    if QSettings is None:
        return ''
    try:
        return str(QSettings('GaGGo', 'IPTVPro').value('remote_pin', '') or '').strip()
    except Exception:
        return ''


def _vault_failed():
    return _PIN_VAULT_FAILED


def reset_pin_vault_failure():
    """V13: called after the user saves a new PIN from Settings."""
    global _PIN_VAULT_FAILED, _PIN_WARNED
    _PIN_VAULT_FAILED = False
    _PIN_WARNED = False


def _warn_pin_vault():
    """Log once, locally, when a configured PIN cannot be decrypted."""
    global _PIN_VAULT_FAILED, _PIN_WARNED
    _PIN_VAULT_FAILED = True
    if _PIN_WARNED:
        return
    _PIN_WARNED = True
    try:
        import activity_log
        activity_log.log('warn', 'Fjärrkontroll: PIN-vaulten kunde inte dekrypteras — '
                                 'åtkomst spärrad tills PIN:n sätts om lokalt.')
    except Exception:
        pass


def _configured_pin():
    """V16: read the vault unconditionally; never fall back to plaintext.

    An intentionally empty PIN still means no authentication. A *configured*
    PIN that cannot be decrypted — including a token that exists while DPAPI
    is unavailable — returns the sentinel so access fails closed instead of
    silently becoming no-auth. Legacy QSettings values are migrated into the
    vault when possible and are never used as a live credential.
    """
    try:
        import credential_vault
        vpath = credential_vault.vault_path()
        try:
            stored, state = credential_vault.read_secret_state(
                vpath, 'remote_pin', 'remote_pin')
        except Exception:
            stored, state = '', 'failed'
        if state == 'failed':
            _warn_pin_vault()
            return _VAULT_UNAVAILABLE
        if state in ('ok', 'migrated'):
            return stored

        legacy = _legacy_pin()
        if legacy:
            # Migrate the old plaintext pin once, but only into the encrypted
            # vault. If that fails, fail closed rather than authenticating
            # with a plaintext value on disk.
            try:
                if credential_vault.write_secret(
                        vpath, 'remote_pin', legacy, 'remote_pin'):
                    try:
                        QSettings('GaGGo', 'IPTVPro').remove('remote_pin')
                    except Exception:
                        pass
                    reset_pin_vault_failure()
                    return legacy
            except Exception:
                pass
            _warn_pin_vault()
            return _VAULT_UNAVAILABLE
        return ''
    except Exception as exc:
        try:
            import error_guard
            error_guard.log_event('remote PIN read', _redact(exc))
        except Exception:
            pass
        _warn_pin_vault()
        return _VAULT_UNAVAILABLE


def _validate_command(command):
    """Return True only for allowlisted commands with safe arguments."""
    if command in _CMD_EXACT:
        return True
    if not any(command.startswith(prefix) for prefix in _CMD_PREFIXES):
        return False
    prefix, value = command.split(':', 1)
    prefix += ':'
    value = value.strip()
    if prefix == 'play_rad:':
        # V11: resolve and validate the host, not just its spelling. The old
        # check accepted 127.1, 127.0.0.1.nip.io and user:pass@host URLs.
        try:
            import net_guard
            return net_guard.public_url_allowed(value)
        except Exception:
            return False
    if prefix == 'zap:':
        return bool(value) and value.isdigit()
    if prefix == 'macro:':
        return value.isdigit() and 1 <= int(value) <= 9
    if prefix == 'quickprofile:':
        return value.isdigit() and 1 <= int(value) <= 8
    if prefix in ('vol:', 'sleep:'):
        try:
            number = int(value)
        except ValueError:
            return False
        low, high = (0, 100) if prefix == 'vol:' else (1, 240)
        return low <= number <= high
    # play_live:/play_fav:/play_vod: IDs are parsed as integers by the GUI.
    return True


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip_addr, _ = s.getsockname()
        s.close()
        return str(ip_addr)
    except Exception:
        return '127.0.0.1'

def _allowed_hosts():
    """Build the Host allowlist once per server start (V19).

    Resolving the hostname, the LAN address and the QSettings LAN opt-in used
    to happen on *every* request — including the phone's 3-second ``/now``
    poll. None of those values change while the server is running, so compute
    them once here and capture the immutable frozenset in the Handler.
    """
    allowed = {'127.0.0.1', '::1', 'localhost'}
    try:
        allowed.add(socket.gethostname().lower())
    except Exception:
        pass
    try:
        lan_ip = get_local_ip()
        if lan_ip and lan_ip != '127.0.0.1':
            allowed.add(lan_ip.lower())
    except Exception:
        pass
    try:
        bound = _bind_host()
        if bound and bound != '0.0.0.0':
            allowed.add(bound.lower())
    except Exception:
        pass
    return frozenset(allowed)


def start_remote_server(callback, db_path='iptv.db', state_provider=None,
                        channel_resolver=None):
    allowed_hosts = _allowed_hosts()  # V19: no socket/QSettings I/O per request

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def add_security_headers(self):
            # Security headers to prevent common attacks
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'")
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'DENY')
            self.send_header('X-XSS-Protection', '1; mode=block')

        def respond(self, code=200, content_type='text/html; charset=utf-8', headers=None):
            # Status line MUST be sent before any headers (Python 3.15 writes
            # headers straight to the socket, so ordering matters).
            self.send_response(code)
            self.add_security_headers()
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            if getattr(self, '_pin_deprecated', False):
                # V12: emitted here, never before send_response(). Python 3.15
                # writes headers straight to the socket and breaks on a header
                # that arrives ahead of the HTTP status line.
                self.send_header('X-Gaggo-PIN-Deprecated',
                                 'use X-Gaggo-PIN header instead of ?pin=')
            self.send_header('Content-Type', content_type)
            self.end_headers()

        def respond_text(self, code, text, headers=None):
            self.respond(code, 'text/plain; charset=utf-8', headers)
            self.wfile.write(text.encode('utf-8'))

        def client_ip(self):
            try:
                return str(self.client_address[0]) if self.client_address else ''
            except Exception:
                return ''

        def pin_ok(self, qs=None):
            """Constant-time PIN check + per-IP lockout. Empty PIN = no auth.

            V10: the PIN is accepted from a header (preferred) or the legacy
            query parameter, and the failure ledger is scoped to this client.
            """
            required = _configured_pin()
            if required is _VAULT_UNAVAILABLE:
                return False, 0
            if not required:
                return True, 0
            legacy = False
            supplied = (self.headers.get('X-Gaggo-PIN')
                        or self.headers.get('Authorization', '').removeprefix('Bearer ').strip())
            if not supplied:
                # V12: query PINs remain accepted so old bookmarks keep working,
                # but they are marked deprecated — a URL is stored in browser
                # history and sync, unlike a request header. The served UI and
                # all new docs use X-Gaggo-PIN exclusively.
                supplied = (qs or {}).get('pin', [''])[0]
                legacy = bool(supplied)
            self._pin_deprecated = legacy
            return remote_security.verify(required, supplied, ip=self.client_ip())

        def pin_denied(self, retry):
            if _vault_failed():
                self.respond_text(503, '⛔ PIN-vaulten är otillgänglig — '
                                       'sätt en ny PIN lokalt i Inställningar.')
                return
            if retry > 0:
                self.respond_text(429, f'⛔ För många felaktiga PIN-försök — försök igen om {retry} s.',
                                  {'Retry-After': str(int(retry))})
            else:
                self.respond_text(403, '⛔ 403 Forbidden: invalid PIN')

        def request_host(self):
            """Return (bare host, raw Host header) from this request."""
            raw = (self.headers.get('Host') or '').strip().lower()
            if raw.startswith('['):  # IPv6 literal, optionally with :port
                return raw[1:].split(']', 1)[0], raw
            return (raw.rsplit(':', 1)[0] if ':' in raw else raw), raw

        def origin_ok(self, require_origin=False):
            """V13: Host allowlist + matching Origin closes DNS-rebinding CSRF.

            The old check trusted whatever Host the browser sent, so a
            malicious page could rebind its own domain to 127.0.0.1, read the
            public CSRF token and drive the remote. Only loopback, localhost
            and the app's real LAN address are valid Host values now.
            """
            host, raw_host = self.request_host()
            # V19: ``allowed_hosts`` was resolved once in start_remote_server().
            if host not in allowed_hosts:
                return False
            origin = self.headers.get('Origin')
            if not origin:
                if require_origin:
                    return False
                # The Host allowlist above already defeats DNS rebinding. Keep
                # legacy LAN GET bookmarks working (commands still require a
                # local client via mutation_allowed(legacy_get=True)).
                return True
            try:
                parsed = urlparse(origin)
                origin_host = (parsed.hostname or '').lower()
                origin_port = parsed.port
            except (ValueError, AttributeError):
                return False
            if not origin_host or origin_host != host:
                return False
            try:
                if raw_host.startswith('['):
                    host_port = int(raw_host.split(']:', 1)[1]) if ']:' in raw_host else None
                else:
                    host_port = int(raw_host.rsplit(':', 1)[1]) if ':' in raw_host else None
            except (ValueError, IndexError):
                host_port = None
            if origin_port is not None and host_port is not None and origin_port != host_port:
                return False
            return True

        def csrf_ok(self):
            supplied = str(self.headers.get('X-Gaggo-CSRF') or '')
            # V22: bytes keep the comparison constant-time for non-ASCII input
            # instead of raising TypeError out of the request handler.
            try:
                return bool(supplied) and hmac.compare_digest(
                    supplied.encode('utf-8'), _CSRF_TOKEN.encode('utf-8'))
            except (TypeError, UnicodeError):
                return False

        def mutation_allowed(self, legacy_get=False):
            """V11: POST mutations need a CSRF token; local GET stays compatible."""
            if legacy_get and self.client_ip() not in _LOCAL_IPS:
                self.respond_text(405, '⛔ Använd POST med CSRF-token för kommandon.')
                return False
            # LAN clients must prove their Origin. Loopback clients keep the
            # legacy CSRF-token flow: the Host allowlist above already blocks
            # DNS rebinding, and a local script has no cross-origin token.
            need_origin = not legacy_get and self.client_ip() not in _LOCAL_IPS
            if not self.origin_ok(require_origin=need_origin):
                self.respond_text(403, '⛔ 403 Forbidden: invalid Host/Origin')
                return False
            if not legacy_get and not self.csrf_ok():
                self.respond_text(403, '⛔ 403 Forbidden: invalid CSRF token')
                return False
            return True

        def run_command(self, qs):
            client_ip = self.client_ip()
            if _rate_limited(client_ip):
                self.respond_text(429, '⛔ För många kommandon, försök igen om en stund.')
                return
            c = qs.get('c', ['none'])[0]
            item_id = qs.get('id', [''])[0]
            command = f"{c}:{item_id}" if item_id else c
            if not _validate_command(command):
                self.respond_text(200, f'⛔ Avvisat kommando: {html.escape(c)}')
                return
            try:
                accepted = callback(command)
            except Exception as exc:
                try:
                    import error_guard
                    error_guard.log_event('remote command', str(exc))
                except Exception:
                    pass
                self.respond_text(500, '⛔ Kommandot kunde inte utföras')
                return
            # V16: never claim success when the GUI rejected or failed the
            # command. None is kept as legacy success for third-party callbacks.
            if accepted is False:
                self.respond_text(500, '⛔ Kommandot kunde inte utföras')
                return
            self.respond_text(200, f'▶ Skickat: {html.escape(c)}')

        def run_schedule(self, qs):
            if _rate_limited(self.client_ip() + ':sched'):
                self.respond_text(429, '⛔ För många schemaläggningar, försök igen om en stund.')
                return
            channel = qs.get('channel', [''])[0].strip()[:120]
            # P21/B22: a real EPG key is mandatory. Without it a client could
            # pair another channel's title/time with an arbitrary target.
            channel_key = qs.get('channel_key', [''])[0].strip()[:160]
            title = qs.get('title', [''])[0].strip()[:180]
            try:
                start = float(qs.get('start', ['0'])[0])
                stop = float(qs.get('stop', ['0'])[0])
            except ValueError:
                self.respond_text(400, '⛔ Ogiltig tid')
                return
            now_ts = time.time()
            if (not channel or not channel_key or not title
                    or not (now_ts - 3600 <= start <= now_ts + 30 * 86400)
                    or not (start < stop <= now_ts + 31 * 86400)):
                self.respond_text(400, '⛔ Ogiltigt program')
                return
            conn = None
            try:
                conn = sqlite3.connect(db_path, timeout=30.0)
                known = bool(conn.execute(
                    'SELECT 1 FROM epg_programs '
                    'WHERE start_ts = ? AND title = ? AND channel_key = ? LIMIT 1',
                    (start, title, channel_key)).fetchone())
            except sqlite3.Error:
                known = False
            finally:
                if conn is not None:
                    conn.close()
            if not known:
                self.respond_text(400, '⛔ Programmet finns inte i guiden')
                return
            # V12 C5: XMLTV labels often differ from playlist names. The
            # scheduler tick resolves against the playlist, so do it here too.
            if channel_resolver is not None:
                try:
                    channel = channel_resolver(channel) or channel
                except Exception:
                    pass
            if recording_scheduler.exists(channel, title, start, db_path, stop):
                self.respond_text(200, '⏺ Redan schemalagt')
                return
            # V12 C3: only one VLC instance records at a time. Never accept a
            # silently overlapping schedule from the remote API.
            if recording_scheduler.has_conflict(start, stop, db_path=db_path):
                self.respond_text(409, '⛔ Överlappar en annan inspelning')
                return
            # V24: an explicit phone press is the only way to arm a schedule.
            if recording_consent.add_armed(channel, title, start, stop, db_path):
                self.respond_text(200, f'⏺ Schemalagt: {html.escape(title)}')
            else:
                self.respond_text(500, '⛔ Kunde inte schemalägga')

        def do_POST(self):
            u = urlparse(self.path)
            if u.path not in ('/cmd', '/schedule'):
                self.respond_text(404, '404 Not Found')
                return
            allowed, retry = self.pin_ok({})
            if not allowed:
                self.pin_denied(retry)
                return
            if not self.mutation_allowed():
                return
            try:
                size = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                size = 0
            if size <= 0 or size > 4096:
                self.respond_text(400, '⛔ Ogiltigt formulär')
                return
            try:
                body = self.rfile.read(size).decode('utf-8', 'replace')
            except OSError:
                self.respond_text(400, '⛔ Kunde inte läsa formuläret')
                return
            qs = parse_qs(body, keep_blank_values=True)
            if u.path == '/cmd':
                self.run_command(qs)
            else:
                self.run_schedule(qs)

        def do_GET(self):
            u = urlparse(self.path)
            qs = parse_qs(u.query)
            # V13: the Host allowlist applies to EVERY endpoint, including the
            # public UI shell. A rebound attacker domain can never read the
            # CSRF token or the local status from a browser tab.
            if not self.origin_ok(require_origin=False):
                self.respond_text(403, '⛔ 403 Forbidden: invalid Host/Origin')
                return
            # V10: one auth gate for every data/command endpoint. The UI shell
            # and API docs stay public so the phone can prompt for the PIN.
            if u.path not in ('/', '/api', '/help'):
                allowed, retry = self.pin_ok(qs)
                if not allowed:
                    self.pin_denied(retry)
                    return
            if u.path == '/cmd':
                # Legacy GET is kept only for loopback clients; the phone UI
                # and all LAN clients now use POST with a CSRF token.
                if self.mutation_allowed(legacy_get=True):
                    self.run_command(qs)
            elif u.path == '/list':
                tab = qs.get('tab', ['live'])[0]
                raw_q = qs.get('q', [''])[0].strip()
                # Make user input literal for LIKE (no wildcard injection).
                escaped = raw_q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
                q = f"%{escaped}%"
                out = list()
                conn = None
                try:
                    conn = sqlite3.connect(db_path, timeout=30.0)
                    if tab in ('live', 'fav'):
                        sql = "SELECT id, name, group_name FROM channels WHERE (name LIKE ? ESCAPE '\\' OR group_name LIKE ? ESCAPE '\\')" + (" AND is_favorite = 1" if tab == 'fav' else "") + " ORDER BY is_favorite DESC, name ASC LIMIT 80"
                        for rid, rname, rgrp in conn.execute(sql, (q, q)).fetchall():
                            out.append({'id': rid, 'name': rname, 'group': rgrp})
                    elif tab == 'vod':
                        for rid, rtitle, rcat in conn.execute(
                            "SELECT id, title, category FROM vod_movies WHERE title LIKE ? ESCAPE '\\' OR category LIKE ? ESCAPE '\\' LIMIT 80", (q, q)
                        ).fetchall():
                            out.append({'id': rid, 'name': rtitle, 'group': rcat})
                    elif tab == 'rad':
                        radios = (
                            ('SR P3', 'https://http-live.sr.se/p3-mp3-128', 'Sverige'),
                            ('SR P1', 'https://http-live.sr.se/p1-mp3-128', 'Sverige'),
                            ('SomaFM Groove Salad', 'https://ice1.somafm.com/groovesalad-128-mp3', 'SomaFM'),
                            ('SomaFM Dub Step', 'https://ice1.somafm.com/dubstep-128-mp3', 'SomaFM 420'),
                        )
                        for rn, ru, rg in radios:
                            if raw_q.lower() in rn.lower() or raw_q.lower() in rg.lower():
                                out.append({'id': ru, 'name': rn, 'group': rg})
                except sqlite3.Error:
                    pass
                finally:
                    if conn is not None:
                        conn.close()
                self.respond(200, 'application/json; charset=utf-8')
                self.wfile.write(json.dumps(out).encode('utf-8'))
            elif u.path == '/epg':
                raw_q = qs.get('q', [''])[0].strip()
                escaped = raw_q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
                out = []
                conn = None
                try:
                    import json as _json
                    conn = sqlite3.connect(db_path, timeout=30.0)
                    labels = {}
                    for key, raw in conn.execute('SELECT channel_id, display_names FROM epg_channels'):
                        try:
                            names = _json.loads(raw or '[]')
                            labels[str(key).lower()] = str(names[0]) if names else str(key)
                        except (ValueError, TypeError):
                            labels[str(key).lower()] = str(key)
                    now_ts = time.time()
                    sql = ('SELECT channel_key, start_ts, stop_ts, title FROM epg_programs '
                           "WHERE start_ts < ? AND stop_ts > ?")
                    args = [now_ts + 7 * 86400.0, now_ts]
                    if raw_q:
                        sql += " AND title LIKE ? ESCAPE '\\'"
                        args.append(f'%{escaped}%')
                    sql += ' ORDER BY start_ts ASC LIMIT 60'
                    for key, start, stop, title in conn.execute(sql, args):
                        out.append({
                            'name': labels.get(str(key).lower(), str(key)),
                            # P21: clients must post this exact key back; a
                            # title/time alone can belong to another channel.
                            'channel_key': str(key),
                            'title': title,
                            'start': int(start), 'stop': int(stop),
                            'when': time.strftime('%m-%d %H:%M', time.localtime(start)),
                        })
                except sqlite3.Error:
                    pass
                finally:
                    if conn is not None:
                        conn.close()
                self.respond(200, 'application/json; charset=utf-8')
                self.wfile.write(json.dumps(out).encode('utf-8'))
            elif u.path == '/schedule':
                if self.mutation_allowed(legacy_get=True):
                    self.run_schedule(qs)
            elif u.path == '/macros':
                # V8: read-only macro inventory for the phone "Makron" tab.
                try:
                    import macros as _macros
                    out = [{'slot': slot, 'name': value.get('name', ''),
                            'steps': len(value.get('commands') or [])}
                           for slot, value in sorted((_macros.load()).items())]
                except Exception:
                    out = []
                self.respond(200, 'application/json; charset=utf-8')
                self.wfile.write(json.dumps(out).encode('utf-8'))
            elif u.path == '/recordings':
                # V8: local library metadata only — never a stream URL.
                try:
                    import recording_library as _rl
                    out = []
                    for item in _rl.list_recordings(limit=80):
                        meta = item.get('meta') or {}
                        out.append({
                            'name': item['name'], 'size': item['size'],
                            'when': item['when'],
                            'title': meta.get('title', ''),
                            'channel': meta.get('channel', ''),
                        })
                except Exception:
                    out = []
                self.respond(200, 'application/json; charset=utf-8')
                self.wfile.write(json.dumps(out).encode('utf-8'))
            elif u.path == '/health':
                try:
                    import stream_diag as _sd
                    report = _sd.summary()
                    # V10: Xtream URLs carry username/password in the path.
                    # Show a safe label instead of the raw stream URL.
                    report['worst'] = [{
                        'url': _redact(row[0])[:80], 'ok': row[1], 'fail': row[2],
                        'ms': row[3], 'label': _sd.label(row[0], row),
                    } for row in _sd.worst(20)]
                except Exception:
                    report = {}
                self.respond(200, 'application/json; charset=utf-8')
                self.wfile.write(json.dumps(report).encode('utf-8'))
            elif u.path == '/rules':
                try:
                    import auto_record as _ar
                    out = [{
                        'id': rule.get('id'), 'channel': rule.get('channel', ''),
                        'keyword': rule.get('keyword', ''), 'genre': rule.get('genre', ''),
                        'days': rule.get('days', ''), 'enabled': bool(rule.get('enabled')),
                    } for rule in _ar.list_rules()]
                except Exception:
                    out = []
                self.respond(200, 'application/json; charset=utf-8')
                self.wfile.write(json.dumps(out).encode('utf-8'))
            elif u.path == '/now':
                # V16: the phone polls every 3 s. A 0.75 s local TTL removes
                # redundant GUI snapshots without making the status feel stale.
                def snapshot():
                    try:
                        return (state_provider() or {}) if state_provider else {}
                    except Exception:
                        return {}

                state = local_cache.get('remote:now', 0.75, snapshot)
                self.respond(200, 'application/json; charset=utf-8')
                self.wfile.write(json.dumps(state).encode('utf-8'))
            elif u.path == '/':
                self.respond()
                self.wfile.write(HTML_PAGE.replace(
                    '__CSRF_TOKEN__', _CSRF_TOKEN).encode('utf-8'))
            elif u.path in ('/api', '/help'):
                self.respond()
                self.wfile.write(API_PAGE.encode('utf-8'))
            else:
                self.respond_text(404, '404 Not Found')
    global _SERVER, _SERVER_URL, _SERVER_THREAD
    if _SERVER is not None:
        return _SERVER_URL
    host = _bind_host()
    srv = ThreadingHTTPServer((host, 8420), Handler)
    srv.daemon_threads = True
    _SERVER_THREAD = threading.Thread(
        target=srv.serve_forever, daemon=True, name='gago-remote')
    _SERVER_THREAD.start()
    _SERVER = srv
    _SERVER_URL = (f"http://{get_local_ip()}:8420" if host == '0.0.0.0'
                   else 'http://127.0.0.1:8420')
    return _SERVER_URL


def stop_remote_server(timeout=0.8):
    """V11 + V15 + V24: release port 8420 with a hard bound.

    V11 treated "no server running" as False, which made a graceful close look
    like a failure. V15 makes the call idempotent (nothing to stop = success)
    and returns False only when shutdown()/server_close() actually fail, so
    Lifecycle Guardian can record an incomplete shutdown instead of guessing.
    """
    global _SERVER, _SERVER_URL, _SERVER_THREAD
    srv = _SERVER
    thread = _SERVER_THREAD
    _SERVER = None
    _SERVER_THREAD = None
    _SERVER_URL = ''
    local_cache.invalidate('remote:now')
    if srv is None:
        return True
    clean = True

    def note_failure(label, exc):
        nonlocal clean
        clean = False
        try:
            import error_guard
            error_guard.log_event(label, _redact(exc))
        except Exception:
            pass

    # V24: BaseServer.shutdown() waits for serve_forever()'s loop to signal.
    # If the driver thread died before entering that loop it can block forever.
    # Run it in a daemon thread and never wait longer than ``timeout``.
    shutdown_done = threading.Event()

    def _shutdown():
        try:
            srv.shutdown()
        except Exception as exc:
            note_failure('Remote shutdown', exc)
        finally:
            shutdown_done.set()

    worker = threading.Thread(target=_shutdown, name='gaggo-remote-shutdown',
                              daemon=True)
    worker.start()
    if not shutdown_done.wait(max(0.0, float(timeout))):
        note_failure('Remote shutdown timeout',
                     RuntimeError('remote shutdown exceeded the exit budget'))
        return False
    try:
        srv.server_close()
    except Exception as exc:
        note_failure('Remote close', exc)
    if thread is not None:
        thread.join(timeout=min(0.2, max(0.0, float(timeout))))
        if thread.is_alive():
            # Same V14 drain semantics as GUI workers: shutdown() was issued,
            # so a thread finishing its last accept is not a failed close.
            try:
                import error_guard
                error_guard.log_event('Remote accept-loop driver ut', '')
            except Exception:
                pass
    return clean


_SERVER = None
_SERVER_URL = ''
_SERVER_THREAD = None
