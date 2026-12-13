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

  PH.who = function (j) { return j === 'Clermont' ? 'City of Clermont' : j; };

  PH.load = function (name) {
    return fetch('data/' + name + '.json', { cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw new Error(name + ' ' + r.status);
      return r.json();
    });
  };

  PH.params = function () { return new URLSearchParams(location.search); };
  PH.setParams = function (obj) {
    var p = PH.params();
    Object.keys(obj).forEach(function (k) {
      if (obj[k] === null || obj[k] === '' || obj[k] === undefined) p.delete(k); else p.set(k, obj[k]);
    });
    var q = p.toString();
    history.replaceState(null, '', location.pathname + (q ? '?' + q : ''));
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
  }
  PH.theme = function (mode) {
    try { if (mode === 'system') localStorage.removeItem(KEY); else localStorage.setItem(KEY, mode); } catch (e) { /* private mode */ }
    apply(mode);
    document.querySelectorAll('.theme button').forEach(function (b) {
      b.setAttribute('aria-checked', String(b.dataset.mode === mode));
    });
  };

  PH.footer = function (sources, generated) {
    var el = document.querySelector('footer');
    if (!el) return;
    var seen = {}, uniq = [];
    (sources || []).forEach(function (s) {
      var label = s.name.replace(/ \(CivicClerk\)| meeting calendar/, '');
      if (!s.count || seen[label]) return;
      seen[label] = 1;
      uniq.push('<a href="' + PH.esc(s.url) + '">' + PH.esc(label) + '</a>');
    });
    var stamp = generated ? new Date(generated).toLocaleString('en-US', {
      timeZone: 'America/New_York', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'
    }) : '';
    var mode = stored();
    el.innerHTML = '<div class="foot"><p>' + (uniq.length ? 'Listings from ' + uniq.join(', ') + '. ' : '') +
      (stamp ? 'Updated ' + PH.esc(stamp) + '.' : '') + (PH.inCockpit ? ' <a href="/teacher/">Back to Teacher</a>' : '') + '</p>' +
      '<div class="theme" role="radiogroup" aria-label="Appearance">' +
      ['system', 'light', 'dark'].map(function (m) {
        return '<button type="button" role="radio" data-mode="' + m + '" aria-checked="' + (m === mode) + '">' +
          m.charAt(0).toUpperCase() + m.slice(1) + '</button>';
      }).join('') + '</div></div>';
    el.querySelectorAll('.theme button').forEach(function (b) {
      b.addEventListener('click', function () { PH.theme(b.dataset.mode); });
    });
  };
})();
