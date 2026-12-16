# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V5 "NEXT LEVEL V"
## Självanalyserad och självutförd — 2026-11-23

V1 byggde. V2 stabiliserade. V3 gjorde pro. V4 gjorde personlig.
**V5 gör den klok — den lär sig, mäter och ångrar sig.**

---

## Del 1 — Självanalys (gap-analys)

| # | Gap | Status | V5-åtgärd |
|---|-----|--------|-----------|
| C1 | **Ingen lokal smakmodell** — Discover rankar bara trending/top, oavsett vad du tittar på | ❌ | `taste_engine.py`: lär av `watch_history` + `media_saved` + `tags`, "För dig"-rad |
| C2 | **Ingen ångra** — radering av kanal/historik/schema är oåterkallelig | ❌ | `undo_manager.py` + Ctrl+Z + toast med ångra-knapp |
| C3 | **Backup-URL:er är blinda** — ingen latency, ingen succéstatistik, ingen automatisk rankning | ❌ | `stream_health` tabell + mätning + auto-promotion |
| C4 | **Inspelningskonflikter upptäcks inte** — två overlapande schemaläggningar krockar | ❌ | Konfliktdetektor + varning + tydlig markering |
| C5 | **Ingen tidslinje för schemalagda inspelningar** — bara en platt lista | ❌ | "⏺ Schema"-panel i Guide med datum/tid + konfliktfärg |
| C6 | **Ingen batch-test av kanaler** — ⚡ Test är en i taget | ❌ | "⚡ Testa alla" med parallell HEAD/GET +-resultat |
| C7 | **Command Palette saknar de nya V4/V5-kommandona i hjälpen** | ⚠️ | Uppdaterad hjälp + palett |

---

## Del 2 — Faserna

### Fas A — 🧠 Taste Engine
- [x] `taste_engine.py`: viktad profil från historik + sparade + tag co-occurrence
- [x] `recommend(items, limit)` — lokal ranking, ingen extern API
- [x] "✨ För dig"-rad i Discover med en-knapps "Visa alla"

### Fas B — ↩️ Undo
- [x] `undo_manager.py`: stack med (label, undo-callable), max 30
- [x] Ctrl+Z + Command Palette + toast-notis
- [x] Koppla till radera kanal, rensa historik, ta bort schema, unsave

### Fas C — 📡 Stream Health
- [x] `stream_health` tabell (url, ok, fail, last_ms, last_ok)
- [x] Mät latency i `⚡ Test` och vid dead_url
- [x] Auto-promote snabbaste backup-URL

### Fas D — ⏺ Schema & konflikter
- [x] Konfliktdetektor i `recording_scheduler.py`
- [x] "⏺ Schema"-panel i Guide-fliken med konfliktmarkering
- [x] Batch-test av kanaler

### Fas E — Verifiering
- [x] py_compile + offscreen smoke
- [x] Docs + planstatus
- [x] Synka till E:\hmm

---

## ✅ Verifiering (2026-11-23)
- `py_compile`: 22 root-moduler + 6 `media_catalog`-moduler = **28/28 OK**
- Offscreen V5-smoke: **26/26 PASS**
- Offscreen V4-smoke: **29/29 PASS** (bakåtkompatibel)
- Alla ändringar förblir **ocommitade**

## Designprinciper
- Auktoriserade källor endast; allt lokalt; inga credentials i kod.
- Inga frågor — utför som pro. Alla ändringar förblir ocommitade.
