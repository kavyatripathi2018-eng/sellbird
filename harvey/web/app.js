const $ = (id) => document.getElementById(id);
const PAGES = {overview: 'Overview', products: 'Products', prospects: 'Prospects',
               replies: 'Replies', activity: 'Activity', system: 'System'};
const TIERS = {hot: 't-good', warm: 't-waiting', low: 't-idle'};
const JOB_TONES = {done: 't-good', running: 't-active', queued: 't-waiting', failed: 't-bad', cancelled: 't-idle'};
let products = [], productId = Number(localStorage.getItem('product')) || 0;
let state = {}, lastRender = '';

function esc(v) {
  return String(v ?? '').replace(/[&<>"']/g, (c) => '&#' + c.charCodeAt(0) + ';');
}

// SQLite stores UTC.
function when(utc) {
  return new Date(utc.replace(' ', 'T') + 'Z').toLocaleString([], {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit'});
}

async function api(path, method, body) {
  const r = await fetch('/api' + path, {method: method || 'GET',
    headers: body ? {'Content-Type': 'application/json'} : {}, body: body ? JSON.stringify(body) : undefined});
  const data = await r.json().catch(() => ({}));
  if (r.ok) return data;
  const d = data.detail;
  throw new Error(Array.isArray(d) ? d.map((e) => e.loc.at(-1) + ': ' + e.msg).join('. ') : d || 'Something went wrong');
}

function toast(text, bad) {
  document.querySelectorAll('.toast').forEach((t) => t.remove());
  const t = document.createElement('div');
  t.className = 'toast ' + (bad ? 'error' : 'info');
  t.setAttribute('role', bad ? 'alert' : 'status');
  t.textContent = text;
  document.body.append(t);
  setTimeout(() => t.remove(), bad ? 7000 : 3000);
}

const badge = (text, tone) => `<span class="badge ${tone}">${esc(text)}</span>`;
const btn = (label, action, arg, cls) =>
  `<button class="btn ${cls || 'btn-secondary'}" data-do="${action}" data-arg="${esc(arg ?? '')}">${esc(label)}</button>`;
const list = (items) => items && items.length ? '<ul>' + items.map((i) => `<li>${esc(i)}</li>`).join('') + '</ul>' : '<span class="muted">None</span>';
const kv = (label, html) => `<div class="kv"><b>${label}</b>${html}</div>`;
const head = (title, text, actions) =>
  `<div class="section-head"><div><h1>${esc(title)}</h1><p>${esc(text)}</p></div><div class="page-actions">${actions || ''}</div></div>`;
const sec = (title, body, right) =>
  `<section class="sec"><h2>${esc(title)}<span class="h-right">${right || ''}</span></h2><div class="pad">${body}</div></section>`;
const empty = (title, copy, action) =>
  `<div class="empty"><div class="title">${esc(title)}</div><div class="copy">${esc(copy)}</div><div class="btn-group" style="justify-content:center">${action || ''}</div></div>`;

// Which local model call produced this, and a link to its prompt and raw output.
function trace(result) {
  const m = result && result._meta;
  if (!m) return '';
  if (!m.inference_id) return '<span class="muted">rules only</span>';
  return `<button class="trace" data-do="trace" data-arg="${m.inference_id}">${esc(m.model)}, ${Math.round(m.seconds)}s</button>${m.edited ? ' edited' : ''}`;
}

const product = () => products.find((p) => p.id === productId);

// ── Pages ──

const views = {
  async overview() {
    const [c, prospects, replies] = await Promise.all([api('/company'), productId ? api('/prospects?product_id=' + productId) : [], api('/replies')]);
    if (!c.company) {
      return head('Welcome', 'Harvey sells more than one product, using a model that runs on this computer.') +
        empty('Start with a company', 'Add your own under Products, or load the invented demo company with two products, eight prospects and twelve replies.',
          btn('Load the demo data', 'samples', '', 'btn-primary') + '<a class="btn btn-secondary" href="#products">Add my company</a>');
    }
    const p = product();
    const scored = prospects.filter((x) => x.score);
    const sorted = replies.replies.filter((r) => r.result).length;
    const steps = [
      ['Business profile', c.profile, 'job', 'profile', 'Generate'],
      [`Ideal customer for ${p ? p.name : 'a product'}`, p && p.icp, 'job', 'icp', 'Generate'],
      [`Prospects researched and scored (${scored.length} of ${prospects.length})`, prospects.length && scored.length === prospects.length, 'job', 'pipeline', 'Run for all prospects'],
      [`Emails written (${prospects.filter((x) => x.email).length})`, prospects.some((x) => x.email), 'go', 'prospects', 'See prospects'],
      [`Replies sorted (${sorted} of ${replies.replies.length})`, replies.replies.length && sorted === replies.replies.length, 'classify', '', 'Sort replies'],
    ];
    const next = steps.findIndex((s) => !s[1]);
    const rows = steps.map((s, i) => `<div class="row">${badge(s[1] ? 'Done' : 'To do', s[1] ? 't-good' : 't-idle')}<div class="grow t" style="flex:1">${esc(s[0])}</div>${btn(s[1] && s[2] === 'job' ? 'Run again' : s[4], s[2], s[3], i === next ? 'btn-primary btn-sm' : 'btn-secondary btn-sm')}</div>`).join('');
    const top = scored.slice(0, 5).map((x) => `<a class="row link" style="text-decoration:none" href="#prospect/${x.id}"><span class="score">${x.score.total}</span><div style="flex:1"><div class="t">${esc(x.name)}</div><div class="s muted">${esc(x.industry)}, ${esc(x.location)}</div></div>${badge(x.score.tier, TIERS[x.score.tier])}</a>`).join('');
    return head(p ? 'Selling ' + p.name : 'Overview', 'What is done, and who to talk to first.') +
      `<div class="two"><section class="sec"><h2>Workflow</h2><div class="w">${rows}</div></section>
       <section class="sec"><h2>Best prospects</h2><div class="w">${top || '<div class="pad muted">Nobody is scored for this product yet.</div>'}</div></section></div>`;
  },

  async products() {
    const c = await api('/company');
    const co = c.company || {}, pr = c.profile, p = product(), icp = p && p.icp;
    const profile = pr ? `<p>${esc(pr.summary)}</p>` + kv('Customers', esc(pr.customers)) + kv('Why they buy', list(pr.value_propositions)) +
      kv('Proof', list(pr.proof_points)) + kv('What is different', list(pr.differentiators)) + kv('Tone', esc(pr.tone))
      : '<p class="muted">Not generated yet. Harvey writes it from your company notes.</p>';
    const icpHtml = icp ? `<p>${esc(icp.summary)}</p>` + kv('Industries', list(icp.industries)) +
      kv('Company size', `${icp.min_employees} to ${icp.max_employees} people`) + kv('Who decides', list(icp.buyer_roles)) +
      kv('Problems they have', list(icp.pains)) + kv('Bad fit when', list(icp.disqualifiers)) +
      kv('Signals that matter', '<div class="chips">' + Object.entries(icp.signal_priority).sort((a, b) => b[1] - a[1]).map(([k, v]) =>
        `<span class="tag ${v > 1 ? 'acc' : ''}">${esc(k.toLowerCase().replaceAll('_', ' '))} ${v}</span>`).join('') + '</div>')
      : '<p class="muted">Not generated yet. Each product gets its own.</p>';
    return head('Products', 'Your company, what it sells, and who each product is for.', btn('Add a product', 'product', '', 'btn-primary')) +
      `<div class="two"><div class="stack">
        ${sec('Company', co.name ? `<p class="t">${esc(co.name)}</p><p class="mail">${esc(co.about)}</p>` + kv('Emails are signed', esc(co.sender_name) + ', ' + esc(co.sender_role)) : '<p class="muted">Tell Harvey about your company first.</p>', btn(co.name ? 'Edit' : 'Add', 'company', '', 'btn-secondary btn-sm'))}
        ${sec('Business profile', profile, trace(pr) + btn(pr ? 'Generate again' : 'Generate', 'job', 'profile', 'btn-secondary btn-sm'))}
      </div><div class="stack">
        ${p ? sec(p.name, `<p>${esc(p.description)}</p>` + kv('Pricing', esc(p.pricing) || 'Not set') + kv('First email offers', esc(p.offer) || 'Not set') + kv('Notes', esc(p.notes) || 'None'), btn('Edit', 'product', p.id, 'btn-secondary btn-sm') + btn('Delete', 'delete-product', p.id, 'btn-ghost btn-sm')) +
              sec('Ideal customer for ' + p.name, icpHtml, trace(icp) + (icp ? btn('Edit', 'icp', '', 'btn-secondary btn-sm') : '') + btn(icp ? 'Generate again' : 'Generate', 'job', 'icp', 'btn-secondary btn-sm'))
            : sec('No products yet', '<p class="muted">Add the first thing you sell.</p>')}
      </div></div>`;
  },

  async prospects() {
    if (!productId) return head('Prospects', '') + empty('Add a product first', 'Prospects are scored separately for each product.', '<a class="btn btn-primary" href="#products">Go to Products</a>');
    const all = await api('/prospects?product_id=' + productId);
    const rows = all.map((x) => `<tr class="link" data-do="go" data-arg="prospect/${x.id}">
      <td class="num">${x.score ? `<span class="score">${x.score.total}</span>` : '<span class="muted">none</span>'}</td>
      <td><a href="#prospect/${x.id}" class="t">${esc(x.name)}</a><div class="s muted">${esc(x.industry || 'Industry unknown')}${x.employees ? ', ' + x.employees + ' people' : ''}</div></td>
      <td>${esc(x.contact_name)}<div class="s muted">${esc(x.contact_role)}</div></td>
      <td>${x.opted_out ? badge('opted out', 't-bad') : x.score ? badge(x.score.tier + (x.score.provisional ? ', rules only' : ''), TIERS[x.score.tier]) : ''}</td>
      <td title="Research, signals, problem, score, email"><span class="dots">${['research', 'signals', 'problem', 'score', 'email'].map((k) => `<i class="${x[k] ? 'on' : ''}"></i>`).join('')}</span></td>
      <td class="muted">${x.pages} page${x.pages === 1 ? '' : 's'}</td></tr>`).join('');
    return head('Prospects', `Ranked for ${product().name}. Research reads saved pages only, so it works without the internet.`,
      btn('Run the whole workflow', 'job', 'pipeline', 'btn-primary') + btn('Score with rules only', 'quick') + btn('Add', 'prospect') + btn('Import CSV', 'import') + btn('Find on OpenStreetMap', 'discover') + (all.some((x) => x.score) ? `<a class="btn btn-secondary" href="/api/prospects/export?product_id=${productId}">Export CSV</a>` : '')) +
      (all.length ? `<div class="table-card" style="overflow-x:auto"><table><thead><tr><th class="num">Score</th><th>Company</th><th>Contact</th><th>Priority</th><th>Steps</th><th>Saved</th></tr></thead><tbody>${rows}</tbody></table></div>`
        : empty('No prospects yet', 'Add one, import a CSV, or look on OpenStreetMap.', ''));
  },

  async prospect(id) {
    if (!productId) { location.hash = 'products'; return ''; }
    const d = await api(`/prospects/${id}?product_id=${productId}`);
    const p = d.prospect, r = d.research, s = d.signals, pb = d.problem, sc = d.score, m = d.email;
    const ev = Object.fromEntries((r ? r.evidence : []).map((e) => [e.id, e.text]));
    const run = (label, kind) => btn(label, 'step', id + ':' + kind, 'btn-secondary btn-sm');
    const again = (x) => x ? 'Run again' : 'Run';
    const todo = (text) => `<p class="muted">${text}</p>`;
    return head(p.name, [p.industry, p.location, p.employees && p.employees + ' people', [p.contact_name, p.contact_role].filter(Boolean).join(', ')].filter(Boolean).join(' · '),
      btn('Run every step', 'step', id + ':all_steps', 'btn-primary') + (p.website ? btn('Read website', 'fetch', id) : '') + btn('Paste notes', 'notes', id) +
      btn(p.opted_out ? 'Undo opt-out' : 'Mark opted out', 'optout', id + ':' + (p.opted_out ? 0 : 1), 'btn-ghost') + btn('Delete', 'delete-prospect', id, 'btn-ghost')) +
      (p.opted_out ? '<div class="banner bad">This person asked not to be contacted. Harvey will not write to them.</div>' : '') +
      `<div class="two"><div class="stack">
      ${sec('Score', sc ? `<p><span class="score" style="font-size:30px">${sc.total}</span> ${badge(sc.tier + (sc.provisional ? ', rules only' : ''), TIERS[sc.tier])}</p>` +
        '<div style="margin-top:14px">' + sc.parts.map((x) => `<div class="scorebar ${x.points < 0 ? 'minus' : ''}"><span>${esc(x.name)}</span><div class="bar"><span style="width:${Math.min(100, Math.abs(x.points) / x.max * 100)}%"></span></div><span class="num">${x.points}/${x.max}</span><small>${esc(x.note)}</small></div>`).join('') + '</div>' +
        (sc.against ? kv('Reason not to', esc(sc.against)) : '') : todo('Needs research, signals and a problem statement.'), trace(sc) + run(again(sc), 'score'))}
      ${sec('Buying signals', s ? (s.signals.map((x) => `<div class="signal">${badge(d.signal_labels[x.type], ['ALREADY_SOLVED', 'COST_CUTTING', 'CLOSING'].includes(x.type) ? 't-bad' : 't-good')} <span class="muted">strength ${x.strength}, found by ${x.found_by}</span><div class="quote">${esc(x.quote)}</div><div class="s">${esc(x.reason)}</div></div>`).join('') || todo('Nothing is happening here that suggests a purchase.')) : todo('Not classified yet.'), trace(s) + run(again(s), 'signals'))}
      ${sec('Research', r ? `<p>${esc(r.overview)}</p>` + kv('How they work today', esc(r.how_they_work_today)) +
        kv('Useful facts', r.useful_facts.map((f) => `<div class="quote">${esc(ev[f.evidence_id])}</div><div class="s" style="margin-bottom:8px">${esc(f.why_it_matters)}</div>`).join('')) + kv('Worth asking', list(r.unknowns)) : todo('Not researched yet.'), trace(r) + run(again(r), 'research'))}
      </div><div class="stack">
      ${sec('Email', m ? `<p class="t">${esc(m.subject)}</p><p class="mail">${esc(m.body)}</p>` + (m.issues.length ? kv('Check before using', list(m.issues)) : '') +
        `<div class="btn-group">${btn('Copy', 'copy', '', 'btn-primary btn-sm')}${btn('Edit', 'email', id, 'btn-secondary btn-sm')}</div><p class="s muted">Harvey writes drafts. Sending is up to you.</p>` : todo('Not written yet.'), trace(m) + run(m ? 'Write again' : 'Write', 'email'))}
      ${sec('Problem statement', pb ? `<p>${esc(pb.problem)}</p>` + kv('What it costs them', esc(pb.consequence)) + kv('How we help', esc(pb.how_we_help)) + kv('Based on', pb.evidence_ids.map((e) => `<div class="quote">${esc(ev[e] || e)}</div>`).join('')) + kv('Confidence', esc(pb.confidence)) : todo('Not written yet.'), trace(pb) + run(again(pb), 'problem'))}
      ${sec('Saved pages', d.pages.map((x) => `<p><span class="t">${esc(x.title || x.url)}</span><br><span class="s muted">${esc(x.url)}, ${x.size} characters, ${esc(x.fetched_with)}</span></p>`).join('') || todo('None. Read the website while online, or paste some notes.'))}
      </div></div>`;
  },

  async replies() {
    const d = await api('/replies');
    const tones = {interested: 't-good', meeting_request: 't-good', question: 't-active', objection: 't-waiting', unsubscribe: 't-bad', not_interested: 't-bad'};
    const labelled = d.replies.filter((r) => r.expected && r.result);
    const right = labelled.filter((r) => r.expected === r.result.intent).length;
    const cards = d.replies.map((r) => {
      const x = r.result;
      return `<section class="sec"><h2>${esc(r.prospect || 'Unknown sender')}<span class="h-right">${x ? `<button class="trace" data-do="trace" data-arg="${r.inference_id}">call #${r.inference_id}</button>` : ''}${esc(r.product || '')}</span></h2><div class="pad">
        <div class="quote">${esc(r.body)}</div>${x ? `<p style="margin-top:12px">${badge(x.intent.replaceAll('_', ' '), tones[x.intent] || 't-idle')} <span class="muted">${esc(x.sentiment)}${x.objection !== 'none' ? ', objection: ' + esc(x.objection.replaceAll('_', ' ')) : ''}${x.decided_by !== 'model' ? ', set by the ' + esc(x.decided_by) : ''}${r.expected && r.expected !== x.intent ? ', expected ' + esc(r.expected.replaceAll('_', ' ')) : ''}</span></p>` +
          kv('Next step', esc(x.next_step)) + (x.suggested_reply ? kv('Suggested answer', `<div class="mail">${esc(x.suggested_reply)}</div>`) : '') : '<p class="muted" style="margin-top:10px">Not sorted yet.</p>'}</div></section>`;
    }).join('');
    return head('Replies', labelled.length ? `Matches the expected label on ${right} of ${labelled.length} sample replies.` : 'Paste a reply and Harvey says what it means and what to do next.',
      btn('Add a reply', 'reply', '', 'btn-primary') + btn('Sort all unsorted', 'classify')) +
      (d.replies.length ? `<div class="secs">${cards}</div>` : empty('No replies yet', 'Paste one, or load the demo data.', ''));
  },

  async activity() {
    const [jobs, calls] = await Promise.all([api('/jobs'), api('/inferences')]);
    const waiting = jobs.some((j) => j.status === 'queued');
    return head('Activity', 'The work queue, and every call to the local model.', waiting ? btn('Cancel waiting jobs', 'clear') : '') +
      `<div class="stack"><section class="sec"><h2>Queue</h2><div style="overflow-x:auto"><table><tbody>${jobs.slice(0, 8).map((j) => `<tr><td>${badge(j.status, JOB_TONES[j.status])}</td><td>${esc(j.label)}${j.error ? `<div class="s muted">${esc(j.error)}</div>` : ''}</td><td class="num muted">${when(j.finished_at || j.started_at || j.created_at)}</td><td class="num">${['failed', 'cancelled'].includes(j.status) ? btn('Try again', 'retry', j.id, 'btn-secondary btn-sm') : ''}</td></tr>`).join('') || '<tr><td class="muted">Nothing has run yet.</td></tr>'}</tbody></table></div></section>
      <section class="sec"><h2>Local model calls<span class="h-right">also in data/logs/inference.log</span></h2><div style="overflow-x:auto"><table><thead><tr><th>#</th><th>Task</th><th>Model</th><th>Endpoint</th><th class="num">Tokens in / out</th><th class="num">Seconds</th><th class="num">Tokens/s</th><th>Mode</th></tr></thead><tbody>${calls.map((c) => `<tr class="link" data-do="trace" data-arg="${c.id}"><td><button class="trace" data-do="trace" data-arg="${c.id}">${c.id}</button></td><td>${esc(c.task.replaceAll('_', ' '))}${c.status === 'error' ? ' ' + badge('error', 't-bad') : ''}</td><td>${esc(c.model)}</td><td class="mono s">${esc(c.endpoint)}</td><td class="num">${c.prompt_tokens ?? ''} / ${c.output_tokens ?? ''}</td><td class="num">${c.seconds}</td><td class="num">${c.tokens_per_second ?? ''}</td><td>${c.offline ? 'offline' : 'online'}</td></tr>`).join('')}</tbody></table></div></section></div>`;
  },

  async system() {
    const d = await api('/system');
    const h = d.hardware, b = d.brain, rec = d.recommended;
    const have = new Set(b.installed.map((m) => m.name));
    const options = [...new Set([b.model, ...have])].map((m) => `<option ${m === b.model ? 'selected' : ''}>${esc(m)}</option>`).join('');
    return head('System', 'This computer, the model it runs, and what leaves it.') + `<div class="two"><div class="stack">
      ${sec('Local model', `<p>${badge(b.ready ? 'Ready' : b.running ? 'Model missing' : 'Ollama is not running', b.ready ? 't-good' : 't-bad')}</p>` + (b.problem ? `<p>${esc(b.problem)}</p>` : '') +
        kv('Model in use', `<select class="form-input" id="model">${options}</select>`) + kv('Where it runs', `<code>${esc(d.ollama_url)}</code>`) + kv('Embeddings', `<code>${esc(d.embedding_model)}</code>, on this computer`))}
      ${sec('Internet', `<p>${d.offline ? 'Offline mode is on. Harvey refuses every connection that is not local.' : 'Only finding businesses and reading their websites use the internet. Model calls never do.'}</p>` +
        kv('Outside connections by the app ' + (d.offline ? 'since offline mode was turned on' : 'since it started'), d.network.length ? list(d.network.map((n) => `${n.at} ${n.host}${n.blocked ? ' (blocked)' : ''}`)) : 'None'), btn(d.offline ? 'Turn offline mode off' : 'Turn offline mode on', 'offline', d.offline ? 0 : 1, 'btn-secondary btn-sm'))}
      </div><div class="stack">
      ${sec('This computer', kv('Processor', `${esc(h.cpu)}, ${h.cores} cores`) + kv('Memory', `${h.ram_gb} GB, ${h.ram_free_gb} GB free now`) + kv('GPU for models', h.gpus.length ? list(h.gpus.map((g) => `${g.name}, ${g.memory_gb} GB`)) : 'None found. That is fine, models run on the processor.') + kv('Recommended', `<span class="t">${esc(rec.name)}</span>, ${esc(rec.reason)}`) + (rec.warning ? `<p class="muted">${esc(rec.warning)}</p>` : ''))}
      <section class="sec"><h2>Model sizes</h2><table><tbody>${d.models.map((m) => `<tr><td><span class="t">${esc(m.name)}</span><div class="s muted">${esc(m.for)}</div></td><td>${esc(m.tier)}</td><td class="num">${m.download_gb} GB</td><td>${have.has(m.name) ? badge('installed', 't-good') : `<code>ollama pull ${esc(m.name)}</code>`}</td></tr>`).join('')}</tbody></table></section>
      </div></div>`;
  },
};

// ── Dialogs ──

function form(title, fields, save) {
  const d = $('dialog');
  d.innerHTML = `<form method="dialog"><h2>${esc(title)}</h2>${fields.map((f) => `<div class="form-group"><label class="form-label" for="f-${f.key}">${esc(f.label)}</label>${f.rows ?
    `<textarea class="form-input" id="f-${f.key}" rows="${f.rows}" ${f.need ? 'required' : ''}>${esc(f.value)}</textarea>` : f.options ?
    `<select class="form-input" id="f-${f.key}">${f.options.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join('')}</select>` :
    `<input class="form-input" id="f-${f.key}" type="${f.type || 'text'}" value="${esc(f.value)}" ${f.need ? 'required' : ''}>`}${f.hint ? `<div class="form-hint">${esc(f.hint)}</div>` : ''}</div>`).join('')}
    <p id="form-error" style="color:var(--bad)" role="alert"></p><div class="btn-group"><button class="btn btn-primary" type="submit">Save</button><button class="btn btn-ghost" type="button" data-do="close">Cancel</button></div></form>`;
  d.querySelector('form').onsubmit = async (e) => {
    e.preventDefault();
    const values = {};
    for (const f of fields) {
      const v = $('f-' + f.key).value.trim();
      values[f.key] = f.type === 'number' ? (v ? Number(v) : null) : f.lines ? v.split('\n').map((s) => s.trim()).filter(Boolean) : v;
    }
    const submit = d.querySelector('[type=submit]');
    submit.disabled = true;
    try { const note = await save(values); d.close(); toast(note || 'Saved'); await refresh(true); }
    catch (err) { $('form-error').textContent = err.message; submit.disabled = false; }
  };
  d.showModal();
}

const field = (key, label, value, more) => ({key, label, value: value ?? '', ...more});

const actions = {
  go: (arg) => { location.hash = arg; },
  close: () => $('dialog').close(),
  samples: async () => { await api('/samples', 'POST'); toast('Demo data loaded'); },
  job: async (kind) => { queued(await api('/jobs', 'POST', {kind, product_id: productId || null})); },
  step: async (arg) => { const [id, kind] = arg.split(':'); queued(await api('/jobs', 'POST', {kind, product_id: productId, prospect_id: Number(id)})); },
  fetch: async (id) => { queued(await api('/jobs', 'POST', {kind: 'fetch', prospect_id: Number(id)})); },
  classify: async () => { const r = await api('/replies/classify', 'POST'); toast(r.queued ? r.queued + ' replies queued' : 'Nothing left to sort'); },
  quick: async () => { const r = await api(`/products/${productId}/quick-score`, 'POST'); toast(`${r.scored} scored with rules only` + (r.skipped.length ? `, ${r.skipped.length} skipped` : '')); },
  retry: (id) => api(`/jobs/${id}/retry`, 'POST'),
  clear: () => api('/jobs/clear', 'POST'),
  offline: (on) => api('/offline', 'POST', {on: on === '1'}),
  optout: (arg) => { const [id, on] = arg.split(':'); return api(`/prospects/${id}/opt-out`, 'POST', {on: on === '1'}); },
  'delete-prospect': async (id) => { if (confirm('Delete this prospect and everything written about it?')) { await api('/prospects/' + id, 'DELETE'); location.hash = 'prospects'; } },
  'delete-product': async (id) => { if (confirm('Delete this product with its scores and emails?')) { await api('/products/' + id, 'DELETE'); productId = 0; await loadProducts(); } },
  copy: async () => { const id = location.hash.split('/')[1]; const m = (await api(`/prospects/${id}?product_id=${productId}`)).email; await navigator.clipboard.writeText(`Subject: ${m.subject}\n\n${m.body}`); toast('Copied'); },
  trace: async (id) => {
    const c = await api('/inferences/' + id);
    $('dialog').innerHTML = `<h2>Model call #${c.id}</h2><p>${esc(c.model)} at <code>${esc(c.endpoint)}</code>, ${when(c.created_at)}, ${c.seconds}s, ${c.offline ? 'offline' : 'online'}</p>${c.error ? `<p style="color:var(--bad)">${esc(c.error)}</p>` : ''}<div class="kv" style="margin-top:14px"><b>What the model wrote</b><pre class="raw">${esc(c.response || 'nothing')}</pre><b>What it was asked</b><pre class="raw">${esc(c.prompt)}</pre></div>${btn('Close', 'close')}`;
    $('dialog').showModal();
  },
  company: async () => {
    const c = (await api('/company')).company || {};
    form('Company', [field('name', 'Name', c.name, {need: 1}), field('website', 'Website', c.website), field('sender_name', 'Emails are signed by', c.sender_name), field('sender_role', 'Their role', c.sender_role),
      field('about', 'About the company', c.about, {rows: 10, need: 1, hint: 'What you do, who buys, any real results. The business profile uses only this.'})], (v) => api('/company', 'PUT', v));
  },
  product: (id) => {
    const p = products.find((x) => x.id === Number(id)) || {};
    form(p.id ? 'Edit ' + p.name : 'New product', [field('name', 'Name', p.name, {need: 1}), field('description', 'What it does', p.description, {rows: 4, need: 1}), field('pricing', 'Pricing', p.pricing),
      field('offer', 'What the first email offers', p.offer, {hint: 'Something free and specific they can say yes to.'}), field('notes', 'Notes: limits, who it does not suit', p.notes, {rows: 3})],
      async (v) => { const r = await api(p.id ? '/products/' + p.id : '/products', p.id ? 'PUT' : 'POST', v); productId = r.id; localStorage.setItem('product', productId); await loadProducts(); });
  },
  icp: () => {
    const i = product().icp, lines = (key, label) => field(key, label + ', one per line', i[key].join('\n'), {rows: 4, lines: 1});
    form('Ideal customer', [lines('industries', 'Industries'), field('min_employees', 'Smallest size', i.min_employees, {type: 'number', need: 1}), field('max_employees', 'Largest size', i.max_employees, {type: 'number', need: 1}),
      lines('buyer_roles', 'Who decides'), lines('pains', 'Problems they have'), lines('disqualifiers', 'Bad fit when')], (v) => api(`/products/${productId}/icp`, 'PUT', v));
  },
  prospect: () => form('Add a prospect', [field('name', 'Company', '', {need: 1}), field('website', 'Website'), field('industry', 'Industry'), field('employees', 'Employees', '', {type: 'number'}), field('location', 'Location'),
    field('contact_name', 'Contact'), field('contact_role', 'Their role'), field('contact_email', 'Email')], async (v) => { await api('/prospects', 'POST', v); }),
  import: () => form('Import CSV', [field('csv', 'Paste the file', '', {rows: 10, need: 1, hint: 'Columns: name (needed), website, industry, employees, location, contact_name, contact_role, contact_email'})],
    async (v) => { const r = await api('/prospects/import', 'POST', v); return `${r.added} added, ${r.skipped} skipped`; }),
  discover: () => form('Find on OpenStreetMap', [field('term', 'Kind of business', 'dentist', {need: 1, hint: 'For example dentist, clinic, restaurant, lawyer. Needs the internet.'}), field('city', 'City', '', {need: 1}), field('limit', 'How many', 10, {type: 'number'})],
    async (v) => { const r = await api('/prospects/discover', 'POST', v); return `${r.found} found, ${r.added} new`; }),
  notes: (id) => form('Paste notes', [field('text', 'Anything you know about them', '', {rows: 10, need: 1, hint: 'Saved here and used as research. Full sentences work best.'})], async (v) => { await api(`/prospects/${id}/text`, 'POST', v); }),
  email: async (id) => {
    const m = (await api(`/prospects/${id}?product_id=${productId}`)).email;
    form('Edit email', [field('subject', 'Subject', m.subject, {need: 1}), field('body', 'Body', m.body, {rows: 14, need: 1})], async (v) => { await api(`/prospects/${id}/email?product_id=${productId}`, 'PUT', v); });
  },
  reply: async () => {
    const people = productId ? await api('/prospects?product_id=' + productId) : [];
    form('Add a reply', [field('prospect_id', 'From', '', {options: [['', 'Someone else'], ...people.map((p) => [p.id, p.name])]}), field('body', 'What they wrote', '', {rows: 7, need: 1})],
      async (v) => { await api('/replies', 'POST', {body: v.body, prospect_id: Number(v.prospect_id) || null, product_id: productId || null}); return 'Added to the queue'; });
  },
};

function queued(r) { toast(r.waiting_for ? 'Queued. It will run when the model is back.' : 'Added to the queue'); }

document.addEventListener('click', async (e) => {
  const el = e.target.closest('[data-do]');
  if (!el) return;
  if (e.target.closest('a') && el.tagName === 'TR') return;
  try {
    await actions[el.dataset.do](el.dataset.arg);
    if (!$('dialog').open) await refresh(true);
  } catch (err) { toast(err.message, true); }
});
document.addEventListener('change', async (e) => {
  if (e.target.id === 'product') { productId = Number(e.target.value); localStorage.setItem('product', productId); await refresh(true); }
  if (e.target.id === 'model') { try { await api('/model', 'POST', {model: e.target.value}); await refresh(true); } catch (err) { toast(err.message, true); } }
});

// ── Drawing ──

async function loadProducts() {
  products = await api('/products');
  if (!product()) productId = products.length ? products[0].id : 0;
  const html = products.map((p) => `<option value="${p.id}" ${p.id === productId ? 'selected' : ''}>${esc(p.name)}</option>`).join('') || '<option value="">No products</option>';
  if ($('product').innerHTML !== html) $('product').innerHTML = html;
  $('product').value = productId || '';
}

function drawHeader() {
  const b = state.brain, waiting = state.jobs.queued || 0;
  $('dot').className = 'status-dot ' + (b.ready ? 'running' : 'offline');
  $('engine').textContent = !b.ready ? (b.running ? b.model + ' is not installed' : 'Ollama is not running') :
    state.running ? state.running.label + (waiting ? `, ${waiting} waiting` : '') : b.model + ' ready';
  $('offline-tag').innerHTML = state.offline ? badge(`Offline mode, ${state.outside_connections} outside connections`, state.outside_connections ? 't-waiting' : 't-good') : '';
}

async function refresh(force) {
  const [name, arg] = (location.hash.slice(1) || 'overview').split('/');
  const view = views[name] ? name : 'overview';
  try {
    state = await api('/status');
    drawHeader();
    await loadProducts();
    const waiting = state.jobs.queued || 0;
    const problem = state.brain.ready ? '' : `<div class="banner bad" role="alert"><span>${esc(state.brain.problem)}${waiting ? ` ${waiting} job${waiting === 1 ? ' is' : 's are'} waiting and will start by ${waiting === 1 ? 'itself' : 'themselves'}.` : ''} Rule-based scoring, editing and export still work. Harvey never switches to a cloud model.</span></div>`;
    const html = problem + await views[view](arg);
    if (location.hash.slice(1).split('/')[0] !== name && location.hash) return;
    // Leave the page alone if nothing changed, or someone is using a control on it.
    if (force || (html !== lastRender && document.activeElement?.id !== 'model')) { $('page').innerHTML = html; lastRender = html; }
  } catch (err) {
    $('dot').className = 'status-dot offline';
    $('engine').textContent = 'Harvey is not answering';
    if (force) toast(err.message, true);
  }
  $('nav').innerHTML = Object.entries(PAGES).map(([k, label]) => `<a class="navitem ${k === view || (view === 'prospect' && k === 'prospects') ? 'on' : ''}" href="#${k}" style="text-decoration:none">${label}</a>`).join('');
}

window.addEventListener('hashchange', () => { window.scrollTo(0, 0); refresh(true); });
refresh(true);
setInterval(() => { if (!document.hidden && !$('dialog').open) refresh(); }, 3000);
