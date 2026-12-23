/* RetailQC shared helpers, themes and the inspection-report renderer */
(function () {
  'use strict';

  /* ---------------------------------------------------------------- basics */
  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.content : '';
  }

  window.apiFetch = function (url, options) {
    var opts = Object.assign({ credentials: 'same-origin' }, options || {});
    var headers = new Headers(opts.headers || {});
    headers.set('X-CSRFToken', csrfToken());
    headers.set('Accept', 'application/json');
    opts.headers = headers;
    return fetch(url, opts);
  };

  var esc = window.escapeHtml = function (value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  };

  window.showToast = function (message, type) {
    var container = document.getElementById('toastContainer');
    if (!container) return;
    var toast = document.createElement('div');
    toast.className = 'toast toast-' + (type || 'info');
    toast.setAttribute('role', type === 'error' ? 'alert' : 'status');
    toast.textContent = message;
    container.appendChild(toast);
    requestAnimationFrame(function () { toast.classList.add('show'); });
    setTimeout(function () {
      toast.classList.remove('show');
      setTimeout(function () { toast.remove(); }, 300);
    }, 4200);
  };

  window.formatDate = function (iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    return d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  };

  window.fmtMs = function (ms) {
    if (typeof ms !== 'number') return '';
    return ms >= 1000 ? (ms / 1000).toFixed(1) + ' s' : Math.round(ms) + ' ms';
  };

  window.logout = async function () {
    try { await window.apiFetch('/auth/api/logout', { method: 'POST' }); } catch (e) { /* redirect regardless */ }
    window.location.href = '/';
  };

  /* ---------------------------------------------------------------- theme */
  window.setTheme = function (name) {
    document.documentElement.setAttribute('data-theme', name);
    try { localStorage.setItem('rqc-theme', name); } catch (e) { /* private mode */ }
    document.querySelectorAll('[data-theme-btn]').forEach(function (b) {
      b.setAttribute('aria-pressed', b.getAttribute('data-theme-btn') === name ? 'true' : 'false');
    });
    document.dispatchEvent(new CustomEvent('themechange'));
  };

  /* ---------------------------------------------------------------- numbers */
  window.countUp = function (root) {
    var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    (root || document).querySelectorAll('[data-count]').forEach(function (el) {
      var target = parseFloat(el.getAttribute('data-count'));
      if (isNaN(target)) return;
      var dec = parseInt(el.getAttribute('data-decimals') || '0', 10);
      var suffix = el.getAttribute('data-suffix') || '';
      var done = function (v) { el.textContent = v.toFixed(dec) + suffix; };
      if (reduce || target === 0) { done(target); return; }
      var t0 = null;
      function step(ts) {
        if (t0 === null) t0 = ts;
        var p = Math.min((ts - t0) / 700, 1);
        done(target * (1 - Math.pow(1 - p, 3)));
        if (p < 1) requestAnimationFrame(step); else done(target);
      }
      requestAnimationFrame(step);
    });
  };

  /* ---------------------------------------------------------------- gauge and bars */
  window.gaugeHtml = function (score) {
    var s = Math.max(0, Math.min(100, Math.round(Number(score) || 0)));
    var tone = s >= 70 ? 'good' : (s >= 40 ? 'warn' : 'bad');
    var c = (2 * Math.PI * 42).toFixed(1);
    return '<div class="gauge gauge-' + tone + '" data-score="' + s + '" role="img" aria-label="Quality score ' + s + ' out of 100">' +
      '<svg viewBox="0 0 100 100" aria-hidden="true"><circle class="gauge-track" cx="50" cy="50" r="42"></circle>' +
      '<circle class="gauge-arc" cx="50" cy="50" r="42" stroke-dasharray="' + c + '" stroke-dashoffset="' + c + '" transform="rotate(-90 50 50)"></circle></svg>' +
      '<div class="gauge-text"><strong>' + s + '</strong><span>of 100</span></div></div>';
  };

  window.mountGauges = function (root) {
    (root || document).querySelectorAll('.gauge[data-score]').forEach(function (g) {
      var arc = g.querySelector('.gauge-arc');
      var c = parseFloat(arc.getAttribute('stroke-dasharray'));
      var s = parseFloat(g.getAttribute('data-score'));
      requestAnimationFrame(function () {
        requestAnimationFrame(function () { arc.style.strokeDashoffset = (c * (1 - s / 100)).toFixed(1); });
      });
    });
  };

  window.mountBars = function (root) {
    (root || document).querySelectorAll('.bar-fill[data-w]').forEach(function (el) {
      var w = parseFloat(el.getAttribute('data-w'));
      requestAnimationFrame(function () {
        requestAnimationFrame(function () { el.style.width = Math.max(0, Math.min(100, w)) + '%'; });
      });
    });
  };

  /* ---------------------------------------------------------------- pieces */
  function chipList(list, cls) {
    return (list || []).map(function (t) { return '<span class="chip ' + (cls || '') + '">' + esc(t) + '</span>'; }).join('');
  }

  window.chipsHtml = function (item) {
    var a = item.analysis || {};
    return '<div class="chips">' +
      (item.category ? '<span class="chip">' + esc(item.category) + '</span>' : '') +
      (item.brand ? '<span class="chip">Brand: ' + esc(item.brand) + '</span>' : '') +
      (a.condition_grade ? '<span class="chip chip-soft">Grade ' + esc(a.condition_grade) + '</span>' : '') + '</div>';
  };

  window.tagHtml = function (item) {
    return '<div class="tag"><h2>' + esc(item.product_name || 'Unspecified product') + '</h2>' + window.chipsHtml(item) + '</div>';
  };

  window.factsHtml = function (item) {
    var a = item.analysis || {};
    var good = item.prediction === 'Good';
    var conf = Number(item.confidence_percent != null ? item.confidence_percent : item.confidence) || 0;
    var goodScore = item.good_score != null ? item.good_score : (good ? conf : 100 - conf);
    var badScore = item.defective_score != null ? item.defective_score : (good ? 100 - conf : conf);
    return '<div class="facts">' +
      (typeof a.quality_score === 'number' ? window.gaugeHtml(a.quality_score) : '') +
      '<div class="facts-side">' +
        '<div class="meter"><div class="meter-row"><span>Confidence in the verdict</span><strong>' + conf.toFixed(1) + '%</strong></div>' +
        '<div class="bar"><div class="bar-fill ' + (good ? 'fill-good' : 'fill-bad') + '" data-w="' + conf + '"></div></div></div>' +
        '<div class="mini-bars">' +
          '<div><div class="meter-row"><span>Good</span><span>' + Number(goodScore).toFixed(1) + '%</span></div><div class="bar bar-sm"><div class="bar-fill fill-good" data-w="' + goodScore + '"></div></div></div>' +
          '<div><div class="meter-row"><span>Defective</span><span>' + Number(badScore).toFixed(1) + '%</span></div><div class="bar bar-sm"><div class="bar-fill fill-bad" data-w="' + badScore + '"></div></div></div>' +
        '</div>' +
      '</div></div>';
  };

  /* ---------------------------------------------------------------- viewer: photo, defect boxes, heatmap, stamp */
  var CAPTIONS = {
    boxes: 'Numbers match the defects in the report. Hover a box to highlight it.',
    heat: 'Grad-CAM from the local CNN: warm colors mark regions that pushed it toward Defective.'
  };

  window.viewerHtml = function (item, opts) {
    opts = opts || {};
    var a = item.analysis || {};
    var cc = a.cnn_check || {};
    var good = item.prediction === 'Good';
    var conf = Number(item.confidence_percent != null ? item.confidence_percent : item.confidence) || 0;
    var boxed = (item.defects || []).map(function (d, i) { return { d: d, n: i + 1 }; }).filter(function (x) { return x.d.box; });
    var view = boxed.length ? 'boxes' : 'original';

    var tabs = '<button type="button" class="vtab' + (view === 'original' ? ' active' : '') + '" data-view="original">Photo</button>';
    if (boxed.length) tabs += '<button type="button" class="vtab active" data-view="boxes">Defects (' + boxed.length + ')</button>';
    if (cc.heatmap_url) tabs += '<button type="button" class="vtab" data-view="heat">CNN heatmap</button>';
    var showTabs = boxed.length || cc.heatmap_url;

    var boxHtml = boxed.map(function (x) {
      var b = x.d.box;
      return '<button type="button" class="bbox sev-' + esc(String(x.d.severity).toLowerCase()) + '" data-idx="' + x.n + '" ' +
        'style="left:' + (b[1] / 10) + '%;top:' + (b[0] / 10) + '%;width:' + ((b[3] - b[1]) / 10) + '%;height:' + ((b[2] - b[0]) / 10) + '%" ' +
        'aria-label="Defect ' + x.n + ': ' + esc(x.d.defect) + '"><i>' + x.n + '</i></button>';
    }).join('');

    return '<div class="viewer" data-view="' + view + '">' +
      (showTabs ? '<div class="viewer-tabs" role="group" aria-label="Photo view">' + tabs + '</div>' : '') +
      '<div class="viewer-body"><div class="viewer-stage">' +
        '<img class="viewer-img" src="' + esc(item.image_url) + '" data-original="' + esc(item.image_url) + '" data-heat="' + esc(cc.heatmap_url || '') + '" alt="' + esc(item.product_name || 'Inspected product') + '">' +
        '<div class="boxes">' + boxHtml + '</div></div>' +
        '<div class="stamp ' + (good ? 'stamp-good' : 'stamp-bad') + (opts.press === false ? '' : ' press') + '">' + (good ? 'Good' : 'Defective') + '<small>' + conf.toFixed(1) + '%</small></div>' +
      '</div>' +
      '<p class="viewer-caption"' + (CAPTIONS[view] ? '' : ' hidden') + '>' + esc(CAPTIONS[view] || '') + '</p></div>';
  };

  window.bindViewer = function (root) {
    (root || document).querySelectorAll('.viewer').forEach(function (v) {
      if (v.getAttribute('data-bound')) return;
      v.setAttribute('data-bound', '1');
      v.addEventListener('click', function (e) {
        var t = e.target.closest('.vtab');
        if (!t) return;
        var view = t.getAttribute('data-view');
        v.setAttribute('data-view', view);
        v.querySelectorAll('.vtab').forEach(function (x) { x.classList.toggle('active', x === t); });
        var img = v.querySelector('.viewer-img');
        img.src = view === 'heat' ? img.getAttribute('data-heat') : img.getAttribute('data-original');
        var cap = v.querySelector('.viewer-caption');
        cap.textContent = CAPTIONS[view] || '';
        cap.hidden = !CAPTIONS[view];
      });
    });
  };

  /* hover or focus a numbered box or a defect row: highlight its twin */
  function toggleHl(el, on) {
    var scope = el.closest('.hl-scope') || document;
    scope.querySelectorAll('[data-idx="' + el.getAttribute('data-idx') + '"]').forEach(function (n) { n.classList.toggle('hl', on); });
  }
  ['mouseover', 'focusin'].forEach(function (evt) {
    document.addEventListener(evt, function (e) { var el = e.target.closest && e.target.closest('[data-idx]'); if (el) toggleHl(el, true); });
  });
  ['mouseout', 'focusout'].forEach(function (evt) {
    document.addEventListener(evt, function (e) { var el = e.target.closest && e.target.closest('[data-idx]'); if (el) toggleHl(el, false); });
  });

  /* ---------------------------------------------------------------- report cards */
  function card(title, body, extra) {
    return '<section class="rcard ' + (extra || '') + '"><h3>' + esc(title) + '</h3>' + body + '</section>';
  }

  function modelBox(name, verdict, conf, ms) {
    var good = verdict === 'Good';
    return '<div class="model"><span class="model-name">' + esc(name) + '</span>' +
      '<strong class="model-verdict ' + (good ? 'good' : 'bad') + '">' + esc(verdict) + '</strong>' +
      '<span class="model-meta">' + Number(conf).toFixed(1) + '% sure</span>' +
      (typeof ms === 'number' ? '<span class="model-meta">Answered in ' + esc(window.fmtMs(ms)) + '</span>' : '') + '</div>';
  }

  function compareCard(item) {
    var a = item.analysis || {};
    var cc = a.cnn_check;
    if (!cc) return '';
    var conf = Number(item.confidence_percent != null ? item.confidence_percent : item.confidence) || 0;
    var banner, boxes;
    if ((a.source || '').indexOf('Gemini') === 0) {
      banner = cc.agrees === true ? '<div class="compare-banner agree">Both models agree: ' + esc(item.prediction) + '.</div>'
        : cc.agrees === false ? '<div class="compare-banner disagree">The models disagree. Review this item by hand before you decide.</div>' : '';
      boxes = modelBox('Gemini', item.prediction, conf, a.main_ms) + modelBox('Local CNN', cc.prediction, cc.confidence, cc.ms);
    } else {
      banner = '<div class="compare-banner solo">Judged by the local CNN only.</div>';
      boxes = modelBox('Local CNN', cc.prediction, cc.confidence, cc.ms);
    }
    var note = cc.heatmap_url ? '<p class="disclaimer left">Open the CNN heatmap tab on the photo to see where the network looked.</p>' : '';
    return card('Model comparison', banner + '<div class="compare-grid">' + boxes + '</div>' + note, 'span-2');
  }

  window.reportHtml = function (item) {
    var a = item.analysis || {};
    var defects = item.defects || [];
    var isGood = item.prediction === 'Good';
    var out = '';

    var rows = [
      ['Detected object', item.object_name], ['Category', item.category], ['Brand', item.brand],
      ['Color', a.color], ['Material', a.material], ['Condition grade', a.condition_grade]
    ].filter(function (r) { return r[1]; });
    if (rows.length) {
      var dl = '<dl class="spec-list">' + rows.map(function (r) {
        return '<div><dt>' + esc(r[0]) + '</dt><dd>' + esc(r[1]) + '</dd></div>';
      }).join('') + '</dl>';
      var feats = (a.key_features || []).length
        ? '<p class="mini-title">Key features seen</p><div class="chips">' + chipList(a.key_features, 'chip-soft') + '</div>' : '';
      out += card('Product profile', dl + feats);
    }

    if (a.description || item.explanation) {
      var ov = '';
      if (a.description) ov += '<p class="lead-text">' + esc(a.description) + '</p>';
      if (item.explanation) ov += '<p class="mini-title">Inspector’s summary</p><p>' + esc(item.explanation) + '</p>';
      out += card('Overview', ov);
    }

    if ((a.checks || []).length) {
      var icon = { Pass: '✓', Warning: '!', Fail: '✕' };
      out += card('Inspection checklist', '<div class="check-grid">' + a.checks.map(function (c) {
        return '<div class="check check-' + esc(String(c.status).toLowerCase()) + '"><span class="check-icon">' + (icon[c.status] || '✓') + '</span>' +
          '<div><strong>' + esc(c.area) + '</strong><span class="check-note">' + esc(c.note) + '</span></div></div>';
      }).join('') + '</div>', 'span-2');
    }

    var defectBody;
    if (defects.length) {
      defectBody = '<ul class="defect-list">' + defects.map(function (d, i) {
        return '<li data-idx="' + (i + 1) + '"><span class="defect-num">' + (i + 1) + '</span>' +
          '<span class="sev sev-' + esc(String(d.severity).toLowerCase()) + '">' + esc(d.severity) + '</span>' +
          '<div><strong>' + esc(d.defect) + '</strong>' + (d.location ? '<span class="defect-loc">' + esc(d.location) + '</span>' : '') + '</div>' +
          (d.impact ? '<span class="impact impact-' + esc(String(d.impact).toLowerCase()) + '">' + esc(d.impact) + '</span>' : '') + '</li>';
      }).join('') + '</ul>';
    } else {
      defectBody = '<p class="clean-note">' + (isGood ? '✓ No visible defects found.' : 'No individual defects were listed.') + '</p>';
    }
    out += card('Defects found', defectBody);

    if (item.recommended_action || a.risk_level) {
      var rk = '';
      if (a.risk_level) {
        rk += '<div class="risk-row"><span class="risk-pill risk-' + esc(String(a.risk_level).toLowerCase()) + '">' + esc(a.risk_level) + ' risk</span>' +
          (a.risk_note ? '<span class="risk-note">' + esc(a.risk_note) + '</span>' : '') + '</div>';
      }
      if (item.recommended_action) {
        rk += '<div class="action-box ' + (isGood ? 'action-good' : 'action-bad') + '"><span>Recommended action</span><strong>' + esc(item.recommended_action) + '</strong></div>';
      }
      if ((a.next_steps || []).length) {
        rk += '<p class="mini-title">Next steps</p><ol class="plain-list">' + a.next_steps.map(function (t) { return '<li>' + esc(t) + '</li>'; }).join('') + '</ol>';
      }
      out += card('Risk and recommendation', rk);
    }

    out += compareCard(item);

    var lim = '';
    if ((a.not_verified || []).length) {
      lim += '<ul class="limit-list">' + a.not_verified.map(function (t) { return '<li>' + esc(t) + '</li>'; }).join('') + '</ul>';
    }
    lim += '<p class="disclaimer left">Analysis covers visible external physical or electrical damage only. It does not inspect internal circuitry or connections.</p>';
    out += card('What this photo cannot show', lim, 'span-2');
    return out;
  };

  /* ---------------------------------------------------------------- full report dialog */
  function closeDialog(dlg) {
    if (typeof dlg.close === 'function') dlg.close(); else dlg.removeAttribute('open');
  }

  window.openReportDialog = function (item) {
    var dlg = document.getElementById('reportDialog');
    if (!dlg) {
      dlg = document.createElement('dialog');
      dlg.id = 'reportDialog';
      dlg.className = 'report-dialog hl-scope';
      dlg.setAttribute('aria-label', 'Inspection report');
      document.body.appendChild(dlg);
      dlg.addEventListener('click', function (e) {
        if (e.target === dlg || e.target.closest('.dialog-close')) closeDialog(dlg);
      });
    }
    dlg.innerHTML =
      '<div class="dialog-body">' +
        '<button type="button" class="dialog-close" aria-label="Close report">✕</button>' +
        '<div class="dialog-top">' +
          '<div>' + window.viewerHtml(item) + '</div>' +
          '<div class="dialog-info">' + window.tagHtml(item) +
            '<time class="disclaimer" data-ts="' + esc(item.created_at) + '">' + esc(window.formatDate(item.created_at)) + '</time>' +
            window.factsHtml(item) +
            '<div class="result-actions"><a class="btn btn-primary btn-sm" href="/history/report/' + esc(item.id) + '.pdf">Download PDF</a></div>' +
          '</div>' +
        '</div>' +
        '<div class="report-grid">' + window.reportHtml(item) + '</div>' +
      '</div>';
    if (typeof dlg.showModal === 'function') { if (!dlg.open) dlg.showModal(); } else { dlg.setAttribute('open', ''); }
    dlg.scrollTop = 0;
    window.bindViewer(dlg);
    window.mountGauges(dlg);
    window.mountBars(dlg);
  };

  /* ---------------------------------------------------------------- page ready */
  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('time[data-ts]').forEach(function (el) {
      el.textContent = window.formatDate(el.getAttribute('data-ts'));
    });

    var toggle = document.getElementById('navToggle');
    var links = document.getElementById('navLinks');
    if (toggle && links) {
      toggle.addEventListener('click', function () {
        var open = links.classList.toggle('open');
        toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      });
    }

    var current = document.documentElement.getAttribute('data-theme') || 'petrol';
    document.querySelectorAll('[data-theme-btn]').forEach(function (b) {
      b.setAttribute('aria-pressed', b.getAttribute('data-theme-btn') === current ? 'true' : 'false');
      b.addEventListener('click', function () { window.setTheme(b.getAttribute('data-theme-btn')); });
    });

    window.countUp(document);
  });
})();
