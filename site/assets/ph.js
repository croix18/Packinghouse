/* The Packinghouse: helpers every page shares (dates, escaping, data loading, the footer and its appearance switch). */
(function () {
  'use strict';
  var PH = window.PH = {};

  PH.esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  // Dates are 'YYYY-MM-DD' strings in Clermont time; build them as local dates so nothing shifts a day.
  PH.day = function (iso) { var p = iso.split('-'); return new Date(+p[0], +p[1] - 1, +p[2]); };
  PH.iso = function (d) {
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  };
  PH.today = function () {
    // the site is about Clermont, so "today" is Clermont's today wherever the reader is
    var parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit' })
      .format(new Date());
    return parts;
  };
  PH.addDays = function (iso, n) { var d = PH.day(iso); d.setDate(d.getDate() + n); return PH.iso(d); };
  PH.mon = function (iso) { return PH.day(iso).toLocaleDateString('en-US', { month: 'short' }); };
  PH.dnum = function (iso) { return PH.day(iso).getDate(); };
  PH.long = function (iso) {
    return PH.day(iso).toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' });
  };
  PH.short = function (iso) {
    return PH.day(iso).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' });
  };
  PH.rel = function (iso) {
    var t = PH.today();
    if (iso === t) return 'Today';
    if (iso === PH.addDays(t, 1)) return 'Tomorrow';
    if (iso === PH.addDays(t, -1)) return 'Yesterday';
    return '';
  };
  PH.when = function (iso) {
    return '<div class="when' + (iso === PH.today() ? ' today' : '') + '"><span class="mo">' + PH.esc(PH.mon(iso)) +
      '</span><span class="dy">' + PH.dnum(iso) + '</span></div>';
  };

  PH.weekday = function (iso) { return PH.day(iso).toLocaleDateString('en-US', { weekday: 'long' }); };
  // a day off as the calendar words it: the tag says "No school", so the title doesn't say it again
  PH.off = function (title) {
    var rest = title.replace(/^No school for students:?\s*/i, '');
    if (!rest) return PH.esc(title);
    return '<span class="tag">No school</span>' + PH.esc(rest.charAt(0).toUpperCase() + rest.slice(1));
  };

  PH.who = function (j) { return j === 'Clermont' ? 'City of Clermont' : j; };

  PH.load = function (name) {
    return fetch('data/' + name + '.json', { cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw new Error(name + ' ' + r.status);
      return r.json();
    });
  };

  // a value from the address bar, only if it is one the page knows
  PH.pick = function (value, allowed, fallback) { return allowed.indexOf(value) !== -1 ? value : fallback; };

  PH.params = function () { return new URLSearchParams(location.search); };
  PH.setParams = function (obj) {
    var p = PH.params();
    Object.keys(obj).forEach(function (k) {
      if (obj[k] === null || obj[k] === '' || obj[k] === undefined) p.delete(k); else p.set(k, obj[k]);
    });
    var q = p.toString();
    history.replaceState(history.state, '', location.pathname + (q ? '?' + q : ''));
  };

  // Inside mrshaffer.org's teacher section (/teacher/packinghouse/, behind its password) the pages offer the way back
  PH.inCockpit = /^\/teacher\/packinghouse(\/|$)/.test(location.pathname);
  if (PH.inCockpit) {
    document.addEventListener('DOMContentLoaded', function () {
      var nav = document.querySelector('.nav');
      if (nav) nav.insertAdjacentHTML('afterbegin', '<a class="to-teacher" href="/teacher/">Teacher</a>');
    });
  }

  // ---- appearance: System, Light, Dark (the choice is this device's)
  var KEY = 'packinghouse.theme';
  function stored() { try { return localStorage.getItem(KEY) || 'system'; } catch (e) { return 'system'; } }
  function apply(mode) {
    if (mode === 'light' || mode === 'dark') document.documentElement.setAttribute('data-theme', mode);
    else document.documentElement.removeAttribute('data-theme');
    // the browser's own bar follows the switch, not only the system
    document.querySelectorAll('meta[name="theme-color"]').forEach(function (m) {
      var dark = mode === 'dark' || (mode !== 'light' && /dark/.test(m.media));
      m.content = dark ? '#000000' : '#FBF7EE';
    });
  }
  apply(stored());
  PH.theme = function (mode) {
    try { if (mode === 'system') localStorage.removeItem(KEY); else localStorage.setItem(KEY, mode); } catch (e) { /* private mode */ }
    apply(mode);
    document.querySelectorAll('.theme button').forEach(function (b) {
      b.setAttribute('aria-pressed', String(b.dataset.mode === mode));
    });
  };

  PH.footer = function (sources, generated) {
    var el = document.querySelector('footer');
    if (!el) return;
    // one name for each place the listings come from, however many of its feeds are read
    function named(s) { return s.name.replace(/ \((CivicClerk|BoardDocs|YouTube)\)| meeting calendar| live feeds/g, ''); }
    var seen = {}, uniq = [];
    (sources || []).forEach(function (s) {
      var label = named(s);
      if (!s.count || seen[label]) return;
      seen[label] = 1;
      uniq.push('<a href="' + PH.esc(s.url) + '">' + PH.esc(label) + '</a>');
    });
    var stamp = generated ? new Date(generated).toLocaleString('en-US', {
      timeZone: 'America/New_York', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'
    }) : '';
    // a source that has stopped answering keeps its last copy up: say how old it is
    var old = {};
    (sources || []).forEach(function (s) {
      if (s.ok || !s.count || !s.fetched) return;
      var on = new Date(s.fetched).toLocaleDateString('en-US', { timeZone: 'America/New_York', month: 'long', day: 'numeric' });
      if ((old[on] = old[on] || []).indexOf(named(s)) === -1) old[on].push(named(s));
    });
    var aged = Object.keys(old).map(function (on) {
      return '<strong>' + PH.esc(old[on].join(', ').replace(/, ([^,]*)$/, ' and $1')) + ': last updated ' + PH.esc(on) + '.</strong>';
    }).join(' ');
    var mode = stored();
    el.innerHTML = '<div class="foot"><p>' + (uniq.length ? 'Listings from ' + uniq.join(', ') + '. ' : '') +
      (stamp ? 'Updated ' + PH.esc(stamp) + '.' : '') + (aged ? ' ' + aged : '') + (PH.inCockpit ? ' <a href="/teacher/">Back to Teacher</a>' : '') + '</p>' +
      '<div class="theme" role="group" aria-label="Appearance">' +
      ['system', 'light', 'dark'].map(function (m) {
        return '<button type="button" data-mode="' + m + '" aria-pressed="' + (m === mode) + '">' +
          m.charAt(0).toUpperCase() + m.slice(1) + '</button>';
      }).join('') + '</div></div>';
    el.querySelectorAll('.theme button').forEach(function (b) {
      b.addEventListener('click', function () { PH.theme(b.dataset.mode); });
    });
  };
})();
