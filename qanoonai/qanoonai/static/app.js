/* QanoonAI front end. Vanilla JS: no inline handlers or styles, so a strict CSP can stay on. */
(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const fmtDate = (iso) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || ''); return m ? `${+m[3]} ${MON[+m[2] - 1]} ${m[1]}` : ''; };
  const pkr = (n) => (n ? 'PKR ' + Number(n).toLocaleString('en-US') : 'Not stated');
  const yesNo = (v) => (v === true ? 'Yes' : v === false ? 'No' : 'Depends');
  const years = (n) => (n ? `${n} years` : 'Varies');
  const band = (n) => (n >= 80 ? 'strong' : n >= 60 ? 'moderate' : 'weak');
  const pill = (text, cls) => `<span class="pill ${esc(cls)}">${esc(text)}</span>`;
  const list = (items) => `<ul>${items.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`;
  const state = { cfg: null, res: null, tab: 0, draft: 0 };

  const WHY = {
    no_api_key: 'no Gemini key is configured on the server', quota: 'the Gemini quota is used up', auth: 'the Gemini key was rejected',
    model_not_found: 'the configured Gemini model was not found', bad_json: 'Gemini returned an unreadable answer',
    invalid_response: 'Gemini returned an invalid answer', sdk_not_installed: 'the Gemini SDK is not installed', error: 'Gemini could not be reached',
  };
  const TRACE = { pass: 'Pass', warn: 'Check', fail: 'Fail', info: 'Note' };
  const ROLE = { primary: 'Main provision', alternative: 'Alternative', supplementary: 'Supplementary', procedural: 'Procedure', risk: 'Risk' };

  function modeText(p) {
    const e = p.extraction;
    const tail = 'Every decision below comes from the rule engine and the statute base.';
    if (e.mode === 'gemini') return `Facts were read by Gemini (${e.model}). ${tail}`;
    return `Facts were read by the built-in offline extractor because ${WHY[e.reason] || 'Gemini is unavailable'}. ${tail}`;
  }

  async function api(path, opts) {
    const r = await fetch(path, opts);
    let data = null;
    try { data = await r.json(); } catch (_) { /* not JSON */ }
    if (!r.ok) throw new Error((data && typeof data.detail === 'string' && data.detail) || `Request failed (${r.status}). Please try again.`);
    return data;
  }

  /* ---------- shared fragments ---------- */
  function chips(ids, refs) {
    return (ids || []).filter((i) => refs[i]).map((i) => `<button type="button" class="chip" data-ref="${esc(i)}">${esc(refs[i].cite)}</button>`).join('');
  }
  function artChips(arts, refs) {
    return (arts || []).map((a) => (refs['QSO-' + a] ? chips(['QSO-' + a], refs) : pill('Art. ' + a, 'soft'))).join('');
  }
  const warnList = (w) => (w && w.length ? `<div class="notice" role="note"><strong>Check before you act</strong>${list(w)}</div>` : '');

  /* ---------- verdict header ---------- */
  function stamps(a) {
    const label = { criminal: 'Criminal track', civil: 'Civil track', hybrid_civil_and_criminal: 'Dual remedy' }[a.track] || a.track_label;
    let out = `<div class="stamp stamp-ok">${esc(label)}</div>`;
    if (a.limitation.status === 'expired') out += '<div class="stamp stamp-bad">Time-barred</div>';
    else if (a.limitation.status === 'approaching') out += '<div class="stamp stamp-warn">File soon</div>';
    return out;
  }
  function verdictHtml(res) {
    const a = res.analysis, f = res.facts;
    const rows = [['Amount', pkr(f.amount_pkr)], ['City', f.city || 'Not stated'], ['Incident', fmtDate(f.incident_date) || 'Not stated'],
      ['Stage', a.status_label], ['Other party', f.parties.opposing_party || 'Not named'], ['Claim', a.claim_labels.join(', ') || 'Not identified']];
    return `<div class="verdict"><div class="stamps">${stamps(a)}</div><div class="v-text">
      <h2 class="v-head">${esc(a.headline)}</h2>
      ${a.dual_remedy.active ? `<p>${esc(a.dual_remedy.explanation)}</p>` : ''}
      <dl class="facts">${rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>
      <p class="muted small">${esc(modeText(res.pipeline))}</p></div></div>`;
  }

  /* ---------- card 1: diagnosis ---------- */
  function classBox(c) {
    return `<div class="class"><div><span>Cognizable</span><b>${yesNo(c.cognizable)}</b></div><div><span>Bailable</span><b>${yesNo(c.bailable)}</b></div>
      <div><span>Maximum sentence</span><b>${years(c.max_years)}</b></div><div><span>Triable by</span><b>${esc(c.triable_by || '')}</b></div></div>
      <p class="muted small">${esc(c.bail_position)}${c.note ? ' ' + esc(c.note) : ''}${c.verify ? ' Confirm the latest classification in the Second Schedule CrPC before relying on it.' : ''}</p>`;
  }
  function secHtml(s, open) {
    const prong = s.prong === 'criminal' ? 'Criminal' : s.prong === 'civil' ? 'Civil' : '';
    const ing = s.ingredients.length ? `<h4>Ingredients the court looks for</h4><ul class="ing">${s.ingredients.map((i) =>
      `<li class="${esc(i.status)}"><span class="tick" aria-hidden="true">${i.status === 'stated' ? '\u2713' : '\u25CB'}</span><span>${esc(i.text)} <em>${i.status === 'stated' ? '(covered by your facts)' : '(you must prove this)'}</em></span></li>`).join('')}</ul>` : '';
    return `<details class="sec"${open ? ' open' : ''}><summary><span class="cite">${esc(s.cite)}</span><span class="sec-t">${esc(s.title)}</span>
      <span class="tags">${pill(ROLE[s.role] || s.role, 'role-' + s.role)}${prong ? pill(prong, 'prong') : ''}${s.core ? '' : pill('Supplementary law', 'soft')}</span></summary>
      <div class="sec-body"><p class="muted small">${esc(s.act_name)}</p><p class="why">${esc(s.why)}</p><p>${esc(s.summary)}</p>${ing}
      ${s.punishment ? `<p><strong>Punishment or remedy:</strong> ${esc(s.punishment)}</p>` : ''}${s.classification ? classBox(s.classification) : ''}
      ${s.principles.length ? `<h4>Settled principles</h4>${list(s.principles)}` : ''}
      ${s.procedure.length ? `<h4>How to do it</h4><ol>${s.procedure.map((p) => `<li>${esc(p)}</li>`).join('')}</ol>` : ''}</div></details>`;
  }
  function forumHtml(f) {
    const rows = [];
    if (f.civil) rows.push(`<div class="forum"><h4>Civil suit</h4><p><strong>${esc(f.civil.court)}</strong></p><p>${esc(f.civil.basis)}</p><p class="muted small">${esc(f.civil.note)}</p></div>`);
    if (f.criminal) rows.push(`<div class="forum"><h4>Criminal case</h4><p><strong>Report at:</strong> ${esc(f.criminal.police_station)}</p><p><strong>Trial court:</strong> ${esc(f.criminal.trial_court)}</p><p><strong>If police refuse:</strong> ${esc(f.criminal.justice_of_peace)}</p></div>`);
    return `<div class="forums">${rows.join('')}</div>${f.high_court ? `<p class="muted">Appeals and revisions go to the ${esc(f.high_court)}.</p>` : ''}`;
  }
  function cardDiagnosis(res) {
    const a = res.analysis, main = ['primary', 'alternative', 'supplementary'];
    const prim = a.sections.filter((s) => main.includes(s.role)), rest = a.sections.filter((s) => !main.includes(s.role));
    return `${warnList(a.warnings)}<h3 class="h">Applicable provisions</h3>${prim.map((s, i) => secHtml(s, i === 0)).join('') || '<p>No specific provision could be matched. Add more detail and analyze again.</p>'}
      <h3 class="h">Procedure and limitation provisions that apply</h3>${rest.map((s) => secHtml(s, false)).join('')}
      <h3 class="h">Competent court and jurisdiction</h3>${forumHtml(a.forums)}`;
  }

  /* ---------- card 2: KRR logic and deadlines ---------- */
  function limitHtml(L, refs) {
    if (!L.applicable) return `<h3 class="h">Deadline audit</h3><p>${esc((L.notes || [])[0] || '')}</p>`;
    if (L.status === 'unknown') return `<h3 class="h">Deadline audit</h3><div class="notice"><p>${esc((L.notes || [])[0] || '')}</p></div>`;
    const kind = L.status === 'expired' ? 'bad' : L.status === 'approaching' ? 'warn' : 'ok';
    const word = L.status === 'expired' ? `Expired ${Math.abs(L.days_remaining)} days ago` : `${L.days_remaining} days remaining`;
    const name = L.status === 'expired' ? 'Time-barred' : L.status === 'approaching' ? 'Approaching' : 'Within time';
    return `<h3 class="h">Deadline audit</h3><div class="limit"><div class="limit-top">${pill(name, 'lim-' + kind)}<strong>${esc(word)}</strong></div>
      <div class="gauge" role="img" aria-label="${L.percent_elapsed}% of the limitation period has passed"><i class="g-${kind}" data-w="${L.percent_elapsed}"></i></div>
      <div class="gauge-l"><span>${esc(fmtDate(L.start_date))}<br><small>${esc(L.operative.start_desc)}</small></span><span class="r">${esc(fmtDate(L.expiry_date))}<br><small>${L.period_years} years later</small></span></div>
      <p>Basis: <strong>${esc(L.operative.label)}</strong> ${chips([L.operative.article], refs)}</p>${(L.notes || []).map((n) => `<p>${esc(n)}</p>`).join('')}
      ${L.lifelines && L.lifelines.length ? `<h4>Ways a late claim can still survive</h4><ul>${L.lifelines.map((l) => `<li>${esc(l.text)} ${chips([l.id], refs)}</li>`).join('')}</ul>` : ''}</div>`;
  }
  function offenceTable(a) {
    const rows = a.sections.filter((s) => s.classification && ['primary', 'alternative'].includes(s.role));
    if (!rows.length) return '';
    return `<h3 class="h">Offence classification</h3><div class="scroll"><table><thead><tr><th>Provision</th><th>Cognizable</th><th>Bailable</th><th>Max sentence</th><th>Triable by</th></tr></thead><tbody>
      ${rows.map((s) => `<tr><td>${esc(s.cite)}</td><td>${yesNo(s.classification.cognizable)}</td><td>${yesNo(s.classification.bailable)}</td><td>${years(s.classification.max_years)}</td><td>${esc(s.classification.triable_by || '')}</td></tr>`).join('')}</tbody></table></div>
      ${list(rows.map((s) => `${s.cite}: ${s.classification.bail_position}`))}`;
  }
  function cardLogic(res) {
    const a = res.analysis, refs = res.refs, au = res.citation_audit;
    return `${limitHtml(a.limitation, refs)}${offenceTable(a)}
      <h3 class="h">Rule trace</h3><p class="muted">Each row is one decision taken by deterministic Python rules, with the statute entries that justify it. Select a citation to read the stored text.</p>
      <ol class="trace">${a.trace.map((t) => `<li><span class="tid">${esc(t.id)}</span>${pill(TRACE[t.status] || t.status, 'tr-' + t.status)}<div><strong>${esc(t.title)}</strong><p>${esc(t.detail)}</p>${chips(t.authority, refs)}</div></li>`).join('')}</ol>
      <h3 class="h">Where the AI stops and the rules begin</h3><div class="split">
      <div><h4>Neural layer</h4><p>${esc(modeText(res.pipeline))}</p><p>It only turns your words into structured facts. It never chooses a statute.</p></div>
      <div><h4>Symbolic layer</h4><p>${res.pipeline.rules_evaluated} rules evaluated. ${au.verified} of ${au.checked} statute citations in the drafts were checked against the knowledge base${au.unverified.length ? ` (not found: ${esc(au.unverified.join(', '))})` : ''}. The statute base holds ${res.kb.entries} entries.</p></div></div>`;
  }

  /* ---------- card 3: evidence meter ---------- */
  function cardEvidence(res) {
    const e = res.analysis.evidence, refs = res.refs, comps = e.components.filter((c) => c.applicable && c.score != null);
    return `<div class="meter-wrap"><div class="big"><b>${e.score}%</b><span>${esc(e.grade)}</span></div>
      <div class="meter" role="meter" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${e.score}" aria-label="Evidence readiness score"><i class="m-${band(e.score)}" data-w="${e.score}"></i></div>
      <p class="muted small">Admissibility ${e.admissibility}% (70% of the score) and completeness ${e.completeness == null ? 'not scored' : e.completeness + '%'} (30%).</p>
      ${e.caps.map((c) => `<div class="notice"><p>${esc(c)}</p></div>`).join('')}</div>
      <h3 class="h">Admissibility under the Qanun-e-Shahadat Order</h3>
      ${comps.map((c) => `<div class="comp"><div class="comp-h"><strong>${esc(c.title)}</strong>${artChips(c.articles, refs)}<span>${c.score}%</span></div>
        <div class="meter sm"><i class="m-${band(c.score)}" data-w="${c.score}"></i></div>${c.notes.map((n) => `<p class="muted small">${esc(n)}</p>`).join('')}</div>`).join('') || '<p>No evidence was listed, so nothing can be scored yet.</p>'}
      <div class="split"><div><h3 class="h">Strengths</h3>${e.strengths.length ? `<ul class="good">${e.strengths.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : '<p class="muted">No strong item yet.</p>'}</div>
      <div><h3 class="h">Missing proof and warnings</h3>${e.warnings.length ? `<ul class="bad">${e.warnings.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : '<p class="muted">No gaps found.</p>'}</div></div>
      ${e.checklist.length ? `<h3 class="h">Proof a court expects for this claim</h3><ul class="check">${e.checklist.map((c) => `<li class="${c.met ? 'met' : 'miss'}">${esc(c.label)}${!c.met && c.critical ? '<em>critical</em>' : ''}</li>`).join('')}</ul>` : ''}
      ${e.items.length ? `<h3 class="h">Your evidence, item by item</h3><ul class="items">${e.items.map((i) => `<li><strong>${esc(i.label)}</strong> ${pill(i.rating, 'rt-' + i.rating)} ${artChips(i.articles, refs)}<p class="muted small">${esc(i.note)}</p></li>`).join('')}</ul>` : ''}`;
  }

  /* ---------- card 4: roadmap and draft ---------- */
  function stageHtml(s, refs) {
    const tag = s.status === 'current' ? pill('You are here', 'tr-pass') : s.status === 'done' ? pill('Done', 'soft') : s.status === 'blocked' ? pill('Blocked', 'lim-bad') : '';
    return `<li class="st-${esc(s.status)}"><div class="st-h"><strong>${esc(s.title)}</strong>${tag}${s.optional ? pill('If needed', 'soft') : ''}</div><p>${esc(s.text)}</p>${chips(s.authority, refs)}</li>`;
  }
  const blockHtml = (b) => (b.t === 'rule' ? '<hr>' : `<p class="d-${esc(b.t)}">${esc(b.x)}</p>`);
  function draftHtml(res, idx) {
    const ds = res.drafts;
    if (!ds.length) return res.analysis.claim_types.length ? `<p>No new draft is needed at this stage (${esc(res.analysis.status_label.toLowerCase())}).</p>` : '<p>A draft needs a recognised claim. Add what was promised, paid or done, and by whom, then analyze again.</p>';
    const d = ds[idx] || ds[0];
    const tabs = ds.length > 1 ? `<div class="dtabs" role="group" aria-label="Choose a draft">${ds.map((x, i) => `<button type="button" class="dtab" data-draft="${i}" aria-pressed="${i === idx}">${esc(x.title)}</button>`).join('')}</div>` : '';
    return `${tabs}<p class="muted">${esc(d.summary)}</p>
      <div class="actions"><button type="button" class="btn" data-act="pdf">Download PDF</button><button type="button" class="btn ghost" data-act="txt">Download TXT</button><button type="button" class="btn ghost" data-act="copy">Copy text</button><span id="act-msg" class="muted small" role="status"></span></div>
      <article class="sheet">${d.blocks.map(blockHtml).join('')}</article>
      <p class="muted small">Statutes cited in this draft: ${chips(d.cited, res.refs) || 'none'}</p>
      ${res.facts.parties.user_name ? '' : '<p class="muted small">Your name is not printed on these drafts yet. Add it under Optional details and analyze again.</p>'}`;
  }
  function cardRoadmap(res) {
    const rm = res.analysis.roadmap, lanes = [['criminal', 'Criminal case'], ['civil', 'Civil suit']].filter(([k]) => rm[k]);
    return `<h3 class="h">Step-by-step court roadmap</h3><div class="lanes">${lanes.map(([k, t]) => `<div class="lane"><h4>${t}</h4><ol class="road">${rm[k].map((s) => stageHtml(s, res.refs)).join('')}</ol></div>`).join('')}</div>
      <h3 class="h">Court-ready draft</h3><div id="draft-area">${draftHtml(res, state.draft)}</div>`;
  }

  /* ---------- rendering and events ---------- */
  const TABS = [
    { id: 'diagnosis', label: 'Legal diagnosis', render: cardDiagnosis },
    { id: 'logic', label: 'Logic and deadlines', render: cardLogic },
    { id: 'evidence', label: 'Evidence meter', render: cardEvidence },
    { id: 'roadmap', label: 'Roadmap and draft', render: cardRoadmap },
  ];
  function paintBars() { $$('[data-w]').forEach((el) => { el.style.width = Math.max(0, Math.min(100, +el.dataset.w || 0)) + '%'; }); }

  function renderResults(res) {
    state.res = res; state.tab = 0;
    state.draft = Math.max(0, res.drafts.findIndex((d) => d.primary));
    $('#verdict').innerHTML = verdictHtml(res);
    $('#tabs').innerHTML = TABS.map((t, i) => `<button type="button" role="tab" id="tab-${t.id}" aria-controls="panel-${t.id}" aria-selected="${i === 0}" tabindex="${i === 0 ? 0 : -1}" data-i="${i}"><span class="tn">${i + 1}</span>${esc(t.label)}</button>`).join('');
    $('#panels').innerHTML = TABS.map((t, i) => `<section role="tabpanel" class="panel" id="panel-${t.id}" aria-labelledby="tab-${t.id}"${i ? ' hidden' : ''}>${t.render(res)}</section>`).join('');
    paintBars();
    $('#results').hidden = false;
  }
  function selectTab(i, focus) {
    state.tab = i;
    $$('#tabs [role=tab]').forEach((b, k) => { b.setAttribute('aria-selected', String(k === i)); b.tabIndex = k === i ? 0 : -1; if (focus && k === i) b.focus(); });
    $$('#panels [role=tabpanel]').forEach((p, k) => { p.hidden = k !== i; });
  }
  const currentDraft = () => (state.res && state.res.drafts[state.draft]) || null;
  const slug = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60) || 'legal-draft';
  function saveBlob(blob, name) {
    const url = URL.createObjectURL(blob); const a = document.createElement('a');
    a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
  const say = (m) => { const el = $('#act-msg'); if (el) el.textContent = m; };
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (_) {
      const t = document.createElement('textarea'); t.value = text; t.setAttribute('readonly', ''); t.className = 'sr-copy';
      document.body.appendChild(t); t.select(); let ok = false;
      try { ok = document.execCommand('copy'); } catch (_e) { ok = false; }
      t.remove(); return ok;
    }
  }
  async function onAction(act) {
    const d = currentDraft(); if (!d) return;
    try {
      if (act === 'copy') say((await copyText(d.text)) ? 'Copied to clipboard.' : 'Copy failed: select the text and copy it manually.');
      else if (act === 'txt') { saveBlob(new Blob([d.text], { type: 'text/plain;charset=utf-8' }), `qanoonai-${slug(d.title)}.txt`); say('Text file downloaded.'); }
      else if (act === 'pdf') {
        say('Preparing PDF...');
        const r = await fetch('/api/export-pdf', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: d.title, blocks: d.blocks.map((b) => ({ t: b.t, x: b.x })) }) });
        if (!r.ok) throw new Error('The PDF could not be created.');
        saveBlob(await r.blob(), `qanoonai-${slug(d.title)}.pdf`); say('PDF downloaded.');
      }
    } catch (err) { say(err.message || 'Something went wrong.'); }
  }
  function showRef(id) {
    const r = state.res && state.res.refs[id]; if (!r) return;
    $('#ref-body').innerHTML = `<p class="muted small">${esc(r.act_name)}</p><h3 id="ref-title">${esc(r.cite)}: ${esc(r.title)}</h3><p>${esc(r.summary)}</p>
      ${r.ingredients.length ? `<h4>Ingredients</h4>${list(r.ingredients)}` : ''}${r.punishment ? `<p><strong>Punishment or remedy:</strong> ${esc(r.punishment)}</p>` : ''}
      ${r.principles.length ? `<h4>Principles</h4>${list(r.principles)}` : ''}${r.procedure.length ? `<h4>Procedure</h4>${list(r.procedure)}` : ''}
      ${r.verify ? '<p class="notice">This entry is flagged for verification: confirm the details against the official text before relying on it.</p>' : ''}
      <p class="muted small">Paraphrased in QanoonAI's statute base. Confirm against the official text and latest amendments.</p>`;
    const dlg = $('#ref'); if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
  }

  /* ---------- intake ---------- */
  const showError = (m) => { const el = $('#error'); el.textContent = m; el.hidden = false; };
  const hideError = () => { $('#error').hidden = true; };
  function setBusy(b) {
    $('#go').disabled = b; $('#go').textContent = b ? 'Analyzing...' : 'Analyze my case';
    $$('.sample').forEach((s) => { s.disabled = b; });
    $('#results').setAttribute('aria-busy', String(b));
  }
  function resetOptional() {
    $('#city').value = ''; $('#idate').value = ''; $('#stage').value = ''; $('#uname').value = '';
    $$('#evidence input').forEach((i) => { i.checked = false; });
  }
  async function run() {
    const story = $('#story').value.trim();
    if (story.length < 25) { showError('Please describe the dispute in at least a couple of sentences (25 characters minimum).'); return; }
    hideError(); setBusy(true);
    const payload = { story, city: $('#city').value.trim() || null, incident_date: $('#idate').value || null, police_status: $('#stage').value || null, user_name: $('#uname').value.trim() || null, evidence: $$('#evidence input:checked').map((i) => i.value) };
    try {
      const res = await api('/api/analyze-case', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      renderResults(res);
      const calm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      $('#results').scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'start' });
      $('#verdict').focus({ preventScroll: true });
    } catch (err) { showError(err.message || 'The analysis failed. Please try again.'); } finally { setBusy(false); }
  }
  function buildForm(cfg) {
    $('#samples').innerHTML = cfg.samples.map((s, i) => `<button type="button" class="sample" data-i="${i}" aria-pressed="false"><span class="s-title">${esc(s.title)}</span><span class="s-sub">${esc(s.subtitle)}</span></button>`).join('');
    $('#cities').innerHTML = cfg.cities.map((c) => `<option value="${esc(c)}"></option>`).join('');
    $('#stage').innerHTML = '<option value="">Not stated</option>' + cfg.statuses.map((s) => `<option value="${esc(s.id)}">${esc(s.label)}</option>`).join('');
    $('#evidence').innerHTML = cfg.evidence.map((e) => `<label class="chk"><input type="checkbox" value="${esc(e.id)}"><span>${esc(e.label)}</span></label>`).join('');
    const today = new Date(); $('#idate').max = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
  }
  function init() {
    $('#story').addEventListener('input', () => { $('#count').textContent = $('#story').value.length; });
    $('#case-form').addEventListener('submit', (e) => { e.preventDefault(); run(); });
    $('#samples').addEventListener('click', (e) => {
      const b = e.target.closest('.sample'); if (!b || !state.cfg) return;
      $$('.sample').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
      resetOptional(); $('#story').value = state.cfg.samples[+b.dataset.i].story; $('#count').textContent = $('#story').value.length; run();
    });
    $('#tabs').addEventListener('click', (e) => { const b = e.target.closest('[role=tab]'); if (b) selectTab(+b.dataset.i, false); });
    $('#tabs').addEventListener('keydown', (e) => {
      const n = TABS.length, k = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (k) { e.preventDefault(); selectTab((state.tab + k + n) % n, true); }
      else if (e.key === 'Home') { e.preventDefault(); selectTab(0, true); } else if (e.key === 'End') { e.preventDefault(); selectTab(n - 1, true); }
    });
    document.addEventListener('click', (e) => {
      const ref = e.target.closest('[data-ref]'); if (ref) { showRef(ref.dataset.ref); return; }
      const act = e.target.closest('[data-act]'); if (act) { onAction(act.dataset.act); return; }
      const dt = e.target.closest('[data-draft]');
      if (dt && state.res) { state.draft = +dt.dataset.draft; $('#draft-area').innerHTML = draftHtml(state.res, state.draft); }
    });
    api('/api/config').then((cfg) => { state.cfg = cfg; buildForm(cfg); }).catch(() => showError('Could not reach the QanoonAI server. Check your connection and reload the page.'));
  }

  window.QanoonUI = { render: renderResults };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
