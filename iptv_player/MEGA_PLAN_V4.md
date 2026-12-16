# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V4 "NEXT LEVEL IV"
## Självanalyserad och självutförd — 2026-11-23

V1 byggde grunden. V2 gjorde den stabil. V3 gjorde den pro.
**V4 gör den personlig, prediktiv och oförglömlig.**

---

## Del 1 — Självanalys (gap-analys)

Jag läste hela koden och hittade dessa luckor som V3 lämnade:

| # | Gap | V3-status | V4-åtgärd |
|---|-----|-----------|-----------|
| C1 | **Session glöms** — appen startar alltid på samma flik/kanal | ❌ | Session snapshot: flik, kanal, volym, tema, Discover-filter |
| C2 | **Inga smarta notiser** — inget när fav-kanal spelar något, eller när inspelning klar | ❌ | Toast-baserad alert-motor med regler |
| C3 | **Favoriter är långsamma** — inga Ctrl+1..9-snabbval, inget hotkey för favorit | ❌ | Nummer-favoriter + "⭐ fav current" |
| C4 | **Ambient är platt** — ingen bakgrund/logo/crossfade | ❌ | Backdrop, kanal-initial, crossfade-dimming |
| C5 | **Ingen profil-export** — favoriter + watchlist separat | ❌ | En-knapps "Profilpaket" export/import |
| C6 | **Auto-underhåll saknas** — ingen VACUUM, rotation, health score | ❌ | Vecko-VACUUM, 5-backup rotation, hälsopoäng |
| C7 | **Inspelning är bara manuell** — kan inte schemalägga framtida EPG-program | ❌ | EPG-schemaläggare med timer + toast |
| C8 | **Remote saknar favouriter** — inga snabbval i mobilen | ⚠️ | Favorit-raster på Remote 2.0 |

---

## Del 2 — Faserna

### Fas A — 🧠 Session & kontinuitet
- [x] `session_manager.py`: atomisk, korrupt-tålig snapshot
- [x] `_save_session()` på close + var 30:e sekund
- [x] `_restore_session()` vid start: flik, kanal, volym, tema, Discover-filter

### Fas B — ⚡ Power-toasts & favorit-hotkeys
- [x] `alerts.py`: regel-motor (fav-kanal, EPG-nyckelord, inspelning klar)
- [x] Ctrl+1..9 → spela favorit N; Ctrl+0 → fav current
- [x] Toast-notis vid EPG-match och inspelning

### Fas C — 🌙 Ambient 2.0
- [x] Bakgrundsbild/backdrop + kanalinitial
- [x] Crossfade-dimming vid kanalbyte
- [x] Tema-färgad glow (redan delvis i V3)

### Fas D — 📦 Profilpaket & underhåll
- [x] Export/import av profilpaket (favoriter, watchlist, inställningar)
- [x] Auto-VACUUM + backup-rotation (5)
- [x] Health score i Settings

### Fas E — ⏺ Inspelnings-schemaläggare
- [x] Ny tabell `scheduled_recordings`
- [x] Dialog: välj EPG-program → schemalägg
- [x] Timer som startar/stoppar inspelning + toast

### Fas F — 📱 Remote 2.1
- [x] Favorit-raster + `/favorites` endpoint

### Fas G — Verifiering
- [x] py_compile alla moduler
- [x] Offscreen smoke-test
- [x] Uppdatera docs
- [x] Synka till E:\hmm

---

## ✅ Verifiering (2026-11-23)
- `py_compile`: 19 root-moduler + 6 `media_catalog`-moduler = **25/25 OK**
- Offscreen V4-smoke: **29/29 PASS**
- SettingsDialog-smoke: **7 flikar**, hälsopoäng 95/100, alert-regler sparas
- Alla ändringar förblir **ocommitade**

## Designprinciper
- Auktoriserade källor endast (lokal, Archive.org, TMDB-metadata, Xtream).
- Inga credentials i kod. Allt lokalt.
- Inga frågor — utför som pro.
- Alla ändringar förblir ocommitade.
