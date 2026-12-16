# GaGGo 420 IPTV Pro — **separat, read-only webbkompanjon** (statisk, Netlify-redo)

Detta är **inte** den installerade PyQt5+VLC-appen, **inte** en online-tjänst och
**inte** en public stream-spelare. Det är en **egen, liten, read-only** sajt som
kan publiceras på t.ex. `https://gaggo-projects.netlify.app/`. 

**Vad den GÖR:** visar en lokalt genererad, **redactad, URL-fri** katalog-snapshot
+ read-only `new_releases`/`new_highlights`-rapporter (nyast, höjdpunkter,
datakvalitet, källfördelning, villkor, fingerprint). Filtrera Alla/Filmer/Serier
+ sök. Ingen stream, ingen stream-URL, ingen konto/auth, inget backend, inget
live-uppdatering. 

**Vad den INTE gör (ärligt):** den gör **inte** appen "online med alla
funktioner". PyQt5-GUI, lokal VLC, lokal DB, inspelning, EPG-live, fjärrkontroll
mot `127.0.0.1:8420`, credentials-vault, remote-PIN och alla pinnade kontrakt
**är kvar i desktop-appen** och publiceras inte. Att titta på streams online
kräver en **separat säker webbspelare + lagliga källor + backend** — inte denna
statiska sajt.

---

## Källförtroende + säkerhet

- Endast **auktoriserade källor**: lokala filer, **Archive.org public domain**,
  **TMDB-metadata/trailers/legala länkar**, **egna betalda Xtream-abonnemang**.
- **Inga publicerade stream-URL:er**, ingen crawler-expansion, inget
  HTML/m3u8-harvesting. `playback_url`/`trailer_url`/`watch_url` läses bara som
  **kapabilitet-flaggor** (`has_stream`/`has_trailer`/`has_watch`) och **emitteras
  aldrig**.
- `safe_io.redact()` (enda redaction-boundary) redactar text **före truncering**
  och igen i slutrapporten; snapshoten **omdömskas** efter generering. Inga
  `api_key`/`token`/`password`/`pass`/`secret`/`pin`/`remote_pin`, inga
  `enc:v1:`-token, inga `profile_meta`, inga `config`.
- **Inget påhittat:** saknat `år`/`betyg`/`källa` sägs öppet; `TMDB-nyckel
  saknas`/`TMDB hoppades över`; `unknown`. Inga online-träffar simuleras.
- `app.js` använder `textContent` (aldrig `innerHTML`); hämtar bara den egna
  statiska `data.json`. Ingen ny dependency; inga hemligheter i klientkod.

## Bygg snapshoten

```sh
# från repo-roten, med appens venv
iptv_player/.venv/Scripts/python.exe web/build_web_snapshot.py
# -> web/data.json  (bounded, redacted, URL-free; läser lokal katalog read-only)
```

Ingen app-kod ändras. `remote_server._CMD_EXACT`, `_CMD_PREFIXES`,
`_validate_command()`, `player.play()`, `_zap_play`, V7-schema, `format=6`,
`flow_metrics.VERSION=1`, `requirements.txt` (exakt `PyQt5`, `python-vlc`) är
**orörda**. 

## Publicera på Netlify

1. `python web/build_web_snapshot.py` (lokalt, mot din katalog).
2. Publicera mappen `web/` på Netlify (`publish = "web"`, `command = ""`, se
   `netlify.toml`). **Inga env-keys, inga secrets.**
3. Sajten är statisk read-only; uppdatera `data.json` + redeploya för ny data.
   Inget hämtas live från din lokala app; din `https://gaggo-projects.netlify.app/`
   kan inte nå din lokala `127.0.0.1:8420`.

## Filer

`index.html`, `style.css`, `app.js`, `data.json`, `netlify.toml`,
`build_web_snapshot.py`. 

**Made by GaGGo · read-only · inga streams · inget påhittat.**

---

## V30 WEB-COMPANION NÄSTA NIVÅ

Läs `MEGA_PLAN_V30_WEB_COMPANION.md`. 

- **Tillgänglighet:** skiplänk, `role=tab/tabpanel`, `aria-selected`, `aria-live`, `aria-label`, `noscript`, `:focus-visible`, `prefers-reduced-motion`, tangentbord (`←/→`,`Enter`,`Space`,`/`,`Esc`, knappar). 
- **Read-only detaljdialog:** native `<dialog>`, `textContent`, inget spelas, ingen URL. 
- **Datafrihet:** `⬇ data.json`, `📋 kopiera fingerprint`, `🔄 rensa`. Ingen hemlighet lagrad; ingen backend; inget live. 
- **`web/test_web_companion.py`:** `WEB_TEST checks=N bad=0`, sandbox, öppnar inget riktigt fönster, rör inget app. 
- **`web/requirements.txt`:** **noll extra paket**. Appens `iptv_player/requirements.txt` exakt två körberoenden + märkt `v30.0 WEB-COMPANION`. 
- Pinnat app-kontrakt orört. Read-only, URL-fri, redacted. **blocked/unverified** där relevant; inget påhittat; ingen deploy utan åtkomst. 

---

## V32 TRUSTED READ-ONLY WEB

Se `MEGA_PLAN_V32_TRUSTED_READONLY_WEB.md` + **`web/LEGAL_SOURCES.md`**. 

- **Inte juridisk rådgivning.** ”Det finns redan ute” ≠ rättighet. `blocked`/`unverified`. 
- **Endast auktoriserade källor**; **inga stream-URL:er**, ingen harvesting/site-crawling/HTML/m3u8, inget rehosting, inget kringgå paywall/DRM/geoblock/TOS, inga secrets. 
- `web/test_web_v32.py`: `WEB_V32 checks=N bad=0`. 
