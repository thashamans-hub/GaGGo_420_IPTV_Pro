// Read-only renderer for the locally generated web/data.json snapshot.
// Uses textContent (never innerHTML) so catalog text can't inject markup.
// No streams, no stream-URLs, no backend; only fetches our own static data.json.
(function () {
  'use strict';

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function clear(node) { node.textContent = ''; }
  function $(id) { return document.getElementById(id); }

  var KIND = { movie: 'film', series: 'serie' };
  var SRC = {
    tmdb_metadata: 'TMDB-metadata', archive_org: 'Archive.org public domain',
    local_folder: 'Lokala filer', xtream_vod: 'Eget Xtream-abonnemang',
    unknown: 'Okänd källa'
  };

  var data = null;

  // ---------- View switching ----------
  function showView(name) {
    var panes = document.querySelectorAll('.view-pane');
    for (var i = 0; i < panes.length; i++) {
      panes[i].classList.toggle('hidden', panes[i].id !== 'view-' + name);
    }
    var btns = document.querySelectorAll('.view[data-view]');
    for (var j = 0; j < btns.length; j++) {
      var on = btns[j].getAttribute('data-view') === name;
      btns[j].classList.toggle('active', on);
      btns[j].setAttribute('aria-selected', on ? 'true' : 'false');
    }
  }

  // ---------- Helpers ----------
  function openDetail(it) {
    var d = $('detail');
    if (!d || typeof d.showModal !== 'function') return;
    $('detail_title').textContent = it.title || '(utan titel)';
    $('detail_meta').textContent =
      (KIND[it.kind] || 'objekt') + ' · ' + (it.year ? String(it.year) : 'okänt år') +
      ' · ' + (it.rating != null ? '★ ' + Number(it.rating).toFixed(1) : 'inget betyg') +
      ' · ' + (SRC[it.source] || SRC.unknown);
    var badges = $('detail_badges'); clear(badges);
    if (it.has_stream) badges.appendChild(el('span', null, 'spelbar (kapabilitet, ingen URL)'));
    if (it.has_trailer) badges.appendChild(el('span', null, 'trailer'));
    if (it.has_watch) badges.appendChild(el('span', null, 'legal länk'));
    if (!it.has_stream && !it.has_trailer && !it.has_watch) badges.appendChild(el('span', null, 'metadata-only'));
    $('detail_overview').textContent = it.overview || 'Ingen beskrivning. Ingen stream-URL. Inget spelas.';
    d.showModal();
  }

  function itemCard(it) {
    var card = el('button', 'item item-btn');
    card.type = 'button';
    card.setAttribute('aria-label', 'Öppna read-only detalj för ' + (it.title || 'objekt'));
    card.addEventListener('click', function () { openDetail(it); });
    card.appendChild(el('span', 't', it.title || '(utan titel)'));
    var meta = (KIND[it.kind] || 'objekt') +
      ' · ' + (it.year ? String(it.year) : 'okänt år') +
      ' · ' + (it.rating != null ? '★ ' + Number(it.rating).toFixed(1) : 'inget betyg') +
      ' · ' + (SRC[it.source] || SRC.unknown);
    card.appendChild(el('span', 'm', meta));
    var badges = el('span', 'badges');
    if (it.has_stream) badges.appendChild(el('span', null, 'spelbar (kapabilitet, ingen URL)'));
    if (it.has_trailer) badges.appendChild(el('span', null, 'trailer'));
    if (it.has_watch) badges.appendChild(el('span', null, 'legal länk'));
    if (!it.has_stream && !it.has_trailer && !it.has_watch) badges.appendChild(el('span', null, 'metadata-only'));
    card.appendChild(badges);
    if (it.overview) card.appendChild(el('span', 'o', it.overview));
    return card;
  }

  function fillList(box, items, emptyMsg) {
    clear(box);
    if (!items.length) { box.appendChild(el('div', 'item', emptyMsg || 'Inga objekt.')); return; }
    items.forEach(function (it) { box.appendChild(itemCard(it)); });
  }

  function fillCounts(box, obj, labelFor) {
    clear(box);
    var keys = Object.keys(obj || {}).sort();
    if (!keys.length) { box.appendChild(el('li', null, '(inga objekt)')); return; }
    keys.forEach(function (k) {
      box.appendChild(el('li', null, (labelFor ? labelFor(k) : k) + ': ' + obj[k]));
    });
  }

  // ---------- Views ----------
  function renderSummary() {
    var t = data.totals || {};
    $('summary').textContent =
      '🆕 Totalt: ' + (t.total || 0) + ' · Filmer: ' + (t.movies || 0) +
      ' · Serier: ' + (t.series || 0) + ' · Källor: ' + (t.sources || 0) +
      ' · TMDB-nyckel: ' + (data.tmdb_configured ? 'konfigurerad' : 'saknas') +
      ' · Fingerprint: ' + (data.new_releases_fingerprint || '');
  }

  function renderSourceFilter() {
    var sel = $('source');
    var seen = {}, srcs = [];
    (data.items || []).forEach(function (it) {
      var s = it.source || 'unknown';
      if (!seen[s]) { seen[s] = true; srcs.push(s); }
    });
    srcs.sort();
    clear(sel);
    sel.appendChild(el('option', null, 'Alla källor')).value = 'alla';
    srcs.forEach(function (s) {
      var o = el('option', null, SRC[s] || SRC.unknown); o.value = s; sel.appendChild(o);
    });
  }

  function renderCaveats(box, list) {
    clear(box);
    (list || []).forEach(function (c) { box.appendChild(el('div', null, '• ' + c)); });
  }

  function sorted(items, mode) {
    var arr = items.slice();
    if (mode === 'rating') {
      arr.sort(function (a, b) {
        var ar = a.rating == null ? -1 : a.rating, br = b.rating == null ? -1 : b.rating;
        if (br !== ar) return br - ar;
        return String(a.title || '').toLowerCase().localeCompare(String(b.title || '').toLowerCase());
      });
    } else if (mode === 'title') {
      arr.sort(function (a, b) {
        return String(a.title || '').toLowerCase().localeCompare(String(b.title || '').toLowerCase());
      });
    } else {
      arr.sort(function (a, b) {
        var ay = a.year == null ? -1 : a.year, by = b.year == null ? -1 : b.year;
        if (by !== ay) return by - ay;
        return String(a.title || '').toLowerCase().localeCompare(String(b.title || '').toLowerCase());
      });
    }
    return arr;
  }

  function renderItems() {
    var kind = $('kind').value, source = $('source').value, mode = $('sort').value;
    var q = ($('q').value || '').trim().toLowerCase();
    var items = (data.items || []).filter(function (it) {
      if (kind !== 'alla' && it.kind !== kind) return false;
      if (source !== 'alla' && (it.source || 'unknown') !== source) return false;
      if (!q) return true;
      return String(it.title || '').toLowerCase().indexOf(q) !== -1 ||
             String(it.overview || '').toLowerCase().indexOf(q) !== -1;
    });
    items = sorted(items, mode);
    var shown = items.length, total = (data.items || []).length;
    $('count').textContent = 'Visar ' + shown + ' av ' + total + ' objekt · sökning ' + (q ? 'aktiv' : 'ingen');
    fillList($('items'), items, 'Inga objekt matchar.');
  }

  function renderHighlights() {
    var h = data.highlights || {}, r = data.highlights_report || {};
    $('highlights_summary').textContent =
      '✨ Totalt: ' + (h.total || 0) + ' · ' + (h.score || 0) + '/100 (' + (h.grade || 'okänd') +
      ') · en källa: ' + (h.single_source ? 'ja' : 'nej') +
      ' · saknat år: ' + (h.unknown_year || 0) + ' · saknade betyg: ' + (h.none_rated || 0) +
      ' · spelbara: ' + (h.playable || 0) + ' · trailer: ' + (h.trailer || 0) +
      ' · legala länkar: ' + (h.legal_link || 0) +
      ' · Fingerprint: ' + (data.new_highlights_fingerprint || '');
    fillList($('highlights_newest'), r.newest || [], 'Inga nyast att visa.');
    fillList($('highlights_rated'), r.top_rated || [],
      'Inga betyg i katalogen — Högst betyg kan inte rangordna.');
    $('highlights_text').textContent = data.highlights_text || '';
  }

  function renderQuality() {
    var r = data.highlights_report || {}, q = r.quality || {}, h = data.highlights || {};
    $('quality_summary').textContent =
      'Datakvalitet: ' + (q.score != null ? q.score : h.score || 0) + '/100 (' +
      (q.grade || h.grade || 'okänd') + ') · totalt: ' + (q.total || h.total || 0) +
      ' · med översikt: ' + (q.with_overview || 0) + ' · med år: ' + (q.with_year || 0) +
      ' · med betyg: ' + (q.with_rating || 0) + ' · med trailer: ' + (q.with_trailer || 0) +
      ' · med legal länk: ' + (q.with_legal_link || 0) + ' · spelbara: ' + (q.playable || 0) +
      ' · källor: ' + (q.sources || 0) + ' · en källa: ' + (q.single_source ? 'ja' : 'nej') +
      '\nInget påhittat: saknat år/betyg/källa sägs öppet.';
    fillCounts($('by_kind'), r.by_kind, function (k) { return KIND[k] || k; });
    fillCounts($('by_source'), r.by_source, function (k) { return SRC[k] || SRC.unknown; });
    fillCounts($('by_decade'), r.by_decade, function (k) { return k; });
    var caveats = (r.caveats || []).concat(data.caveats || []);
    var seen = {}, uniq = [];
    caveats.forEach(function (c) { if (!seen[c]) { seen[c] = true; uniq.push(c); } });
    renderCaveats($('quality_caveats'), uniq);
  }

  function renderReport() {
    $('report').textContent = data.report_text || '';
    var box = $('fingerprints'); clear(box);
    box.appendChild(el('li', null, 'new_releases: ' + (data.new_releases_fingerprint || '')));
    box.appendChild(el('li', null, 'new_highlights: ' + (data.new_highlights_fingerprint || '')));
  }

  function renderCaveatsMain() { renderCaveats($('caveats'), data.caveats); }

  function init() {
    renderSummary(); renderSourceFilter(); renderCaveatsMain(); renderItems();
    renderHighlights(); renderQuality(); renderReport();
    var btns = document.querySelectorAll('.view[data-view]');
    for (var i = 0; i < btns.length; i++) {
      btns[i].addEventListener('click', function () { showView(this.getAttribute('data-view')); });
    }
    $('kind').addEventListener('change', renderItems);
    $('source').addEventListener('change', renderItems);
    $('sort').addEventListener('change', renderItems);
    $('q').addEventListener('input', renderItems);

    // V30 keyboard + tangentbord
    function resetFilters() {
      $('q').value = ''; $('kind').value = 'alla';
      if ($('source').querySelector('option[value="alla"]')) $('source').value = 'alla';
      $('sort').value = 'new'; renderItems();
    }
    $('reset').addEventListener('click', resetFilters);

    $('copy_fp').addEventListener('click', function () {
      copyText((data.new_releases_fingerprint || '') + ' ' + (data.new_highlights_fingerprint || ''));
    });

    var nav = document.querySelector('.views');
    nav.addEventListener('keydown', function (e) {
      var items = [].slice.call(nav.querySelectorAll('[data-view]'));
      var idx = items.indexOf(document.activeElement);
      if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
        e.preventDefault();
        var next = (idx + (e.key === 'ArrowRight' ? 1 : -1) + items.length) % items.length;
        items[next].focus();
      } else if ((e.key === 'Enter' || e.key === ' ') && idx >= 0) {
        e.preventDefault();
        showView(items[idx].getAttribute('data-view'));
      }
    });

    document.addEventListener('keydown', function (e) {
      var tag = (e.target && e.target.tagName) || '';
      if (e.key === '/' && tag !== 'INPUT' && tag !== 'TEXTAREA') { e.preventDefault(); $('q').focus(); }
      if (e.key === 'Escape') {
        var d = $('detail'); if (d && d.open) d.close();
      }
    });
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).catch(function () { fallbackCopy(text); });
    } else { fallbackCopy(text); }
  }
  function fallbackCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'absolute'; ta.style.left = '-9999px';
    document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); } catch (e) {}
    document.body.removeChild(ta);
  }

  fetch('data.json', { cache: 'no-store' })
    .then(function (r) { if (!r.ok) throw new Error('data.json ' + r.status); return r.json(); })
    .then(function (json) { data = json || {}; init(); })
    .catch(function (err) {
      $('summary').textContent =
        'Kunde inte läsa data.json. Kör först: python web/build_web_snapshot.py. ' +
        'Ingen data påhittas. (' + err + ')';
    });
})();


