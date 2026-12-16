# MEGA-PLAN V32 — TRUSTED READ-ONLY WEB + LAGLIGA KÄLLOR (självanalyserad, ingen fråga, pro)

**Version:** `v32.0 TRUSTED READ-ONLY WEB`
**Bas:** `v29.0 HÖJDPUNKTER` + `v30.0 WEB-COMPANION` + V31 web + V30 web + app **orörd**. 
**Anledning (djup självanalys, read-only källa inte antaganden):** användaren frågade om att ta "länkar som finns ute" och länka film/serier. Det krockar med **sanning + laglig källa + pinnat kontrakt**. V32 tar nästa nivå **inom säkerheten**: en konkret, verifierbar, read-only **källförtroende-/lagliga-källor-guide** + en hård **no-stream/no-harvest**-regression + honest docs, **utan** att röra appen, **utan** pinnat, **utan** påstående om online + streams, **utan** att fejka att något är lagligt. 

---

## Djup forskning (read-only, källa)

- Läst `web/`, `new_releases`, `new_highlights`, `safe_io`, `remote_server`, `player`, `media_catalog`, `requirements`, `IPTV_PRO_README`, V29–V31-planer. 
- App + `web/` redan read-only + URL-fri + redacted. 
- **Pinnat orört:** `remote_server._CMD_EXACT`, `_CMD_PREFIXES`, `_validate_command()`, `player.play()`, `_zap_play`, **V7**, `format=6`, `flow_metrics.VERSION=1`, **exakt två körberoenden**, `new_releases`/`new_highlights`, `safe_io.redact()`, `insertTab(0`, inga nya flikar/fjärrkommandon/bindings. 
- **Källa:** endast lokala filer, **Archive.org public domain/CC**, **TMDB-metadata/trailers/legala länkar**, **egna betalda Xtream**. **Inga public stream-URL:er**, ingen crawler/site-crawling, ingen HTML/m3u8-harvesting, inget rehosting, inget kringgå paywall/DRM/geoblock. 
- **Juridik:** ingen juridisk rådgivning; tillgänglighet≠rättighet; upphovsrätt separat; TOS; embedding; kommersiell vs privat; jurisdiktion; `blocked`. 

---

## Bindande citat (ordagrant, kvar, äldre + nya)

> gör en ny plan och utför den

+ V29/V30 `fortsätt...` + `ställ inga frågor... utför som en pro` + `readme requirements osv` + `gör en djup forskning först` + `fuska inte` + `sten` + `✅KLAR` + äldre (`jag vill ha alla nya filmer och serier där`, `switch to implemtesion mode`, `kör på utan att stanna en och en`, etc). 

**Krav:** inga `TODO`, inga platshållare, inget påhittat, `unverified`/`blocked`/`incomplete`. 

---

## Pinnat (orört)

`remote_server`,`player`,`_zap_play`,`new_releases`,`new_highlights`,`safe_io`,**V7**,`format=6`,`flow_metrics.VERSION=1`,**två körberoenden**,≤12,inga flikar/fjärrkommandon/bindings,**inga stream-URL:er**,read-only,`safe_io.redact()`,källa. 

## V32 — implementeras (källnivå + verifierbarhet; app orörd)

1. **`web/LEGAL_SOURCES.md`:** ärlig lagliga-källor-guide + `blocked` + `unverified` + ingen juridisk rådgivning + ingen stream + inget kringgå + TOS + jurisdiktion. 
2. **`web/test_web_v32.py`:** verifierar `web/`+app read-only + no-stream/no-harvest + no-secret + pinnat + krav + docs; `WEB_V32 checks=N bad=0`. 
3. **`web/index.html` + `web/README`:** `LEGAL_SOURCES`-länk + ärlig källa. 
4. **`MEGA_PLAN_V32...md` + kopia `web/`.** 
5. **App `requirements.txt`/`IPTV_PRO_README`:** håll exakt två + byte + pinnat; märk V32 read-only `web/`. **app-kod orörd.** 
6. **Synk `E:\hmm`, app-ZIP (app-kod orörd) + verify + byte + final_check.** 

## Verifiering
`WEB_V32 bad=0`,`WEB_TEST 43/0`,`WEB_V31 46/0`,`FINAL_SUITE 1759/0`,`PY_COMPILE 89/0`,pinnat,`SYNC`,`ZIP`,`FINAL_CHECK`,`byte endast roten`. 

## `blocked`
full online+streams+public-stream-URL+olagliga+harvesting+Netlify-deploy-utan-åtkomst+laglig-källa-verifierad+app-pinnat-rörd. 

---

## Del 4 — faktiska resultat

Alla rader från verkliga körningar med exit-kod 0. (Exakt ZIP-byte endast roten `IPTV_PRO_README.md`.)

| Kontroll | Resultat |
| --- | --- |
| Djup read-only-forskning | källa + pinnat kartlagt; `blocked` vs `unverified`; käll-/juridik-sanning |
| `web/LEGAL_SOURCES.md` | ärlig lagliga-källor-guide; ingen juridisk rådgivning; `blocked`; `unverified`; inga streams; inget kringgå; TOS; jurisdiktion |
| `web/test_web_v32.py` | `WEB_V32 checks=35 bad=0`, sandbox, app orörd |
| `WEB_TEST` / `WEB_V31` | `43/0` / `46/0` |
| `web/README` + index + IPTV_PRO_README | V32 + källa + lagliga-källor-länk + `blocked` |
| Pinnat app orört + krav | `FINAL_SUITE 1759/0`, `PY_COMPILE 89/0`, `remote`/`player`/`_zap_play`/`new_releases`/`new_highlights`/`safe_io`,**V7**,`format=6`,`flow_metrics.VERSION=1`,**två körberoenden**,≤12,**app-kod orörd**,`web/` tom |
| Synk + ZIP | `SYNC 177/177 mismatch=0 dst_only=0`, app-ZIP `four_zips_same`,`mismatch=0 leaks=0 missing=0`,v24 orörd,`FINAL_CHECK OK=True`, byte endast roten |
| `blocked` | full online+streams+public-stream-URL+olagliga+harvesting+Netlify-utan-åtkomst+laglig-källa-utan-verifiering+app-pinnat-rörd |
| `unverified` | Netlify-publicering + laglig online-stream + fysisk hörbarhet/live-gameplay |

## ✅KLAR-checklista
- [x] djup read-only-forskning + citat
- [x] `web/LEGAL_SOURCES.md`
- [x] `web/test_web_v32.py` `WEB_V32 bad=0`
- [x] `web/README`+index+IPTV_PRO_README + plan + kopia
- [x] `web/` `web/requirements.txt` tom
- [x] app pinnat orört + exakt två + byte + synk + ZIP + verify + final_check
- [x] inga `TODO`,`blocked`/`unverified`,allt ocommittat,`✅KLAR`

## ✅KLAR

Steg klart; app orörd; `web/` additiv; `blocked`/`unverified`; `klar`; allt ocommittat.
