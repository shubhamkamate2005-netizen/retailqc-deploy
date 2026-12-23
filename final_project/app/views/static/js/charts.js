/* Tiny dependency-free SVG charts for the analytics page. Colors follow the active theme. */
(function () {
  'use strict';
  var esc = window.escapeHtml;

  function css(name, fallback) {
    var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }
  function palette() {
    return {
      good: css('--good', '#4ade80'), bad: css('--bad', '#ff6b5b'), warn: css('--warn', '#fbbf24'),
      orange: css('--orange', '#fb923c'), a1: css('--accent-1', '#ffc83d'), a2: css('--accent-2', '#ff9d2e'),
      dim: css('--text-dim', '#9cb2bc')
    };
  }
  function width(el, min) { return Math.max(min || 280, Math.floor((el && el.clientWidth) || 700)); }
  function empty(el, msg) { el.innerHTML = '<div class="chart-empty">' + esc(msg || 'No data in this period yet.') + '</div>'; }
  function niceMax(v) {
    if (v <= 4) return 4;
    var p = Math.pow(10, Math.floor(Math.log10(v)));
    var n = v / p;
    return (n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
  }
  function legend(items) {
    return '<div class="legend">' + items.map(function (i) { return '<span><i style="background:' + i.color + '"></i>' + esc(i.label) + '</span>'; }).join('') + '</div>';
  }

  /* stacked bars over time */
  function stackedBars(el, labels, series) {
    var n = labels.length, totals = labels.map(function (_, i) { return series.reduce(function (s, x) { return s + x.values[i]; }, 0); });
    var maxV = Math.max.apply(null, totals);
    if (!maxV) return empty(el);
    var W = width(el), H = 250, L = 34, R = 6, T = 10, B = 28, top = niceMax(maxV);
    var plotW = W - L - R, plotH = H - T - B, slot = plotW / n, bw = Math.max(3, slot * 0.68);
    var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Inspections per day">';
    for (var g = 0; g <= 4; g++) {
      var y = T + plotH - (plotH * g / 4);
      svg += '<line class="ch-grid" x1="' + L + '" x2="' + (W - R) + '" y1="' + y + '" y2="' + y + '"/>' +
        '<text class="ch-label" x="' + (L - 6) + '" y="' + (y + 4) + '" text-anchor="end">' + Math.round(top * g / 4) + '</text>';
    }
    var every = Math.ceil(n / Math.max(2, Math.floor(plotW / 70)));
    labels.forEach(function (lab, i) {
      var x = L + slot * i + (slot - bw) / 2, yBase = T + plotH;
      series.forEach(function (s) {
        var h = plotH * s.values[i] / top;
        if (h > 0) {
          svg += '<rect x="' + x.toFixed(1) + '" y="' + (yBase - h).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + h.toFixed(1) + '" rx="2" fill="' + s.color + '"><title>' + esc(lab + ': ' + s.values[i] + ' ' + s.name.toLowerCase()) + '</title></rect>';
          yBase -= h;
        }
      });
      if (i % every === 0) svg += '<text class="ch-label" x="' + (x + bw / 2).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle">' + esc(lab.slice(5)) + '</text>';
    });
    el.innerHTML = svg + '</svg>' + legend(series.map(function (s) { return { label: s.name, color: s.color }; }));
  }

  /* line with gaps for days that have no score */
  function line(el, labels, values, color) {
    var pts = values.map(function (v, i) { return v == null ? null : { v: v, i: i }; }).filter(Boolean);
    if (!pts.length) return empty(el, 'No quality scores in this period yet.');
    var W = width(el), H = 230, L = 34, R = 10, T = 10, B = 28, plotW = W - L - R, plotH = H - T - B, n = labels.length;
    var X = function (i) { return L + (n === 1 ? plotW / 2 : plotW * i / (n - 1)); };
    var Y = function (v) { return T + plotH - plotH * v / 100; };
    var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Average quality score per day">';
    [0, 25, 50, 75, 100].forEach(function (g) {
      svg += '<line class="ch-grid" x1="' + L + '" x2="' + (W - R) + '" y1="' + Y(g) + '" y2="' + Y(g) + '"/><text class="ch-label" x="' + (L - 6) + '" y="' + (Y(g) + 4) + '" text-anchor="end">' + g + '</text>';
    });
    var d = '', prev = -2;
    pts.forEach(function (p) { d += (p.i === prev + 1 ? ' L' : ' M') + X(p.i).toFixed(1) + ' ' + Y(p.v).toFixed(1); prev = p.i; });
    svg += '<path d="' + d.trim() + '" fill="none" stroke="' + color + '" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>';
    pts.forEach(function (p) {
      svg += '<circle cx="' + X(p.i).toFixed(1) + '" cy="' + Y(p.v).toFixed(1) + '" r="4" fill="' + color + '"><title>' + esc(labels[p.i] + ': ' + p.v) + '</title></circle>';
    });
    var every = Math.ceil(n / Math.max(2, Math.floor(plotW / 70)));
    labels.forEach(function (lab, i) { if (i % every === 0) svg += '<text class="ch-label" x="' + X(i).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle">' + esc(lab.slice(5)) + '</text>'; });
    el.innerHTML = svg + '</svg>';
  }

  /* donut with legend */
  function donut(el, items, centerValue, centerLabel) {
    var total = items.reduce(function (s, i) { return s + i.value; }, 0);
    if (!total) return empty(el);
    var r = 60, c = 2 * Math.PI * r, off = 0;
    var svg = '<svg viewBox="0 0 160 160" role="img" aria-label="' + esc(centerLabel) + '"><circle cx="80" cy="80" r="' + r + '" fill="none" stroke="rgb(128 128 128 / .15)" stroke-width="22"/>';
    items.forEach(function (it) {
      if (!it.value) return;
      var len = c * it.value / total;
      svg += '<circle cx="80" cy="80" r="' + r + '" fill="none" stroke="' + it.color + '" stroke-width="22" stroke-dasharray="' + len.toFixed(2) + ' ' + (c - len).toFixed(2) + '" stroke-dashoffset="' + (-off).toFixed(2) + '" transform="rotate(-90 80 80)"><title>' + esc(it.label + ': ' + it.value) + '</title></circle>';
      off += len;
    });
    svg += '<text class="donut-center" x="80" y="82">' + esc(centerValue) + '</text><text class="donut-sub" x="80" y="100">' + esc(centerLabel) + '</text></svg>';
    el.innerHTML = '<div class="donut-wrap">' + svg + legend(items.map(function (i) { return { label: i.label + ' (' + i.value + ')', color: i.color }; })) + '</div>';
  }

  /* horizontal bars */
  function hbars(el, items, color) {
    items = items.filter(function (i) { return i.value > 0; });
    if (!items.length) return empty(el);
    var max = Math.max.apply(null, items.map(function (i) { return i.value; }));
    var rowH = 34, W = width(el), labelW = Math.min(190, Math.round(W * 0.4)), H = items.length * rowH + 4, barMax = W - labelW - 44;
    var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img">';
    items.forEach(function (it, k) {
      var y = k * rowH + 4, w = Math.max(4, barMax * it.value / max);
      var maxChars = Math.max(8, Math.floor(labelW / 7));
      var label = it.label.length > maxChars ? it.label.slice(0, maxChars - 1) + '…' : it.label;
      svg += '<text class="ch-label" x="0" y="' + (y + 17) + '"><title>' + esc(it.label) + '</title>' + esc(label) + '</text>' +
        '<rect x="' + labelW + '" y="' + (y + 4) + '" width="' + w.toFixed(1) + '" height="18" rx="4" fill="' + (it.color || color) + '"><title>' + esc(it.label + ': ' + it.value) + '</title></rect>' +
        '<text class="ch-value" x="' + (labelW + w + 8).toFixed(1) + '" y="' + (y + 18) + '">' + it.value + '</text>';
    });
    el.innerHTML = svg + '</svg>';
  }

  window.RQCharts = { palette: palette, stackedBars: stackedBars, line: line, donut: donut, hbars: hbars };
})();
