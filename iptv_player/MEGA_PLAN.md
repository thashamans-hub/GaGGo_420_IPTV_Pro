# 🚀 GaGGo 420 IPTV Pro — "NEXT LEVEL" Mega Plan

> Mål: ta appen från "fungerande IPTV-spelare" till **proffsig media-kommandocentral**
> — mer polerad, mer kontroll, mer insyn — utan att någonsin bryta regeln om
> **endast auktoriserade källor** (egna filer, public domain, TMDB-metadata, egen Xtream).

---

## Fas 1 — PRO SHELL & ÅTERKOPPLING
| # | Funktion | Status |
|---|----------|--------|
| 1.1 | **Toast-notiser** — themade, animerade meddelanden istället för statuslabel-spam | ✅ |
| 1.2 | **ON AIR-hero** — nu spelande kanal, grupp, EPG + animerad equalizer ovanför videon | ✅ |
| 1.3 | **Command Palette (Ctrl+P)** — sökningar *och* kommandon (spela, REC, tema, scan, guide…) | ✅ |
| 1.4 | Pro tab-ikoner + hint att Ctrl+K / Ctrl+P finns | ✅ (⌘/🔍 i header + hjälptext) |

## Fas 2 — PRO UPPSPELNING
| # | Funktion | Status |
|---|----------|--------|
| 2.1 | **Uppspelningshastighet** (0.25×–3×) för VOD/lokala filmer | ✅ |
| 2.2 | **EQ-presets** (Cinema / Bass / Vocal / 420) kopplade till `set_eq_preset` | ✅ |
| 2.3 | **Ljudenhet-väljare** (VLC audio output list) | ✅ (14 enheter hittades) |
| 2.4 | **Snapshot-galleri** — bläddra, spela visa, radera, öppna mapp | ✅ |

## Fas 3 — PRO INSIKT
| # | Funktion | Status |
|---|----------|--------|
| 3.1 | **Stats-dashboard** — rita grafer från DB: tittaraktivitet, toppgrupper, biblioteksstorlek, EPG-täckning | ✅ |
| 3.2 | **Continue Watching** — senaste historik som snabbval i Discover | ✅ |

## Fas 4 — PRO FJÄRRKONTROLL
| # | Funktion | Status |
|---|----------|--------|
| 4.1 | `/now` + `/api`-dokumentation i webbfjärren | ✅ (+ fixade header-före-status-buggen) |
| 4.2 | Fler kommandon + bättre statusfeedback (search, palette, live status-polling) | ✅ |

## Fas 5 — PRO UNDERHÅLL
| # | Funktion | Status |
|---|----------|--------|
| 5.1 | **Inställningsdialog** — tema, EPG-sources, kataloger, auto-surf, VLC-cache, 6 flikar | ✅ |
| 5.2 | **Backup / Restore** — zip av `iptv.db` + lokal config | ✅ (testad, 780 KB zip) |
| 5.3 | **Health-panel** — cachestorlekar, DB-integritet, rensa poster/blocked/history | ✅ |

## Fas 6 — LEVERANS
| # | Funktion | Status |
|---|----------|--------|
| 6.1 | Full `py_compile` (22/22 moduler) + offscreen GUI-smoke (28/28) | ✅ |
| 6.2 | Live Archive.org (8 objekt) + EPG-källa (HTTP 200) | ✅ |
| 6.3 | Uppdatera `DISCOVER_AND_THEME.md` + `IPTV_PRO_README.md` | ✅ |

**Status: HELA PLANEN GENOMFÖRD ✅** (`_archive_old/` är historiskt arkiv och
undantogs medvetet från kompileringen; de fem gamla filerna där är inte en del
av den aktiva appen och lämnades orörda.)

---

## Designprinciper (gäller hela planen)
- **AuktoriseratONLY** — ingen crawler, ingen HTML/m3u8-höstning, inga främmande stream-URL:er.
- **Befintlig spelare & fönster** — vi bygger vidare, vi byter inte ut appen.
- **Allt lokalt** — credentials/config stannar på datorn, aldrig hårdkodat.
- **Non-blocking** — nätverk/DB i daemon-trådar eller korta transaktioner.
- **Tema-styrt** — nya widgets använder `theme.palette()`/`build_stylesheet()`.

## Nya filer som planeras
- `toast.py` — notis-system
- `widgets.py` — `OnAirBar`, `Equalizer`, `StatChart`
- `settings_dialog.py` — inställningar + health + backup/restore

## Befintliga filer som ändras
- `gui_complete.py`, `player.py`, `remote_server.py`, `theme.py`, docs
