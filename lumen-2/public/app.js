'use strict';

const $ = id => document.getElementById(id);
const SVG_NS = 'http://www.w3.org/2000/svg';
const state = {
  data: null,
  csrf: '',
  sessionId: null,
  messages: [],
  busy: false,
  braidBusy: false,
  view: 'chat',
  gravMode: 'live',
  selectedMirrorId: null,
  customOrbit: null,
};

const titles = {
  chat: 'Shared vocabulary. 7-Shell Resonance & Coherence.',
  mirrors: 'Recovered 7-Shell Canon & Dynamic Resonance Orbits.',
  model: '3-Seed Coherence, Mirror Array & Organ Ecology Lab.',
  memory: 'What we choose to remember.',
  tasks: 'A little space for what comes next.',
  library: 'Grounded in the work we’ve done.',
  self: 'Continuity, with an honest account.',
  activity: 'What happened. What needs your review.',
  context: 'A small handoff. A clear next step.',
};

const MODE_LABELS = {
  scale_5p2m_h8: 'Stage 15 · 4.8M Verified Epistemic + H_8 CDMA',
  scale_1p7m_h8: 'Stage 15 · 1.7M Scale Rung + H_8 CDMA',
  mirrorfield_cdma: 'Stage 14 · Mirrorfield CDMA Fold v0.1 + GDocs',
  mirror_ecology: 'Stage 13 · Coherence + 7-Shell Mirror + GDocs',
  ecology: 'Stage 11A · 3-Organ Ecology Baseline',
  student: 'Stage 11B · Distilled Student',
  backbone_only: 'Control · Backbone Only (g=0)',
  relational_only: 'Ablation · Backbone + Relational',
  dialogue_only: 'Ablation · Backbone + Dialogue',
};

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined && text !== null) element.textContent = String(text);
  return element;
}
function svgEl(tag, attrs = {}) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
  return el;
}
function date(value) {
  if (!value) return '';
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? String(value) : parsed.toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}
function notice(message, success = false) {
  $('notice').textContent = message || '';
  $('notice').className = `notice${success ? ' success' : ''}${message ? '' : ' hidden'}`;
}
async function api(path, options = {}) {
  const method = options.method || 'GET';
  const headers = {};
  if (method !== 'GET') { headers['Content-Type'] = 'application/json'; headers['X-Lumen-Token'] = state.csrf; }
  const response = await fetch(path, { method, headers, ...(method === 'GET' ? {} : { body: JSON.stringify(options.body || {}) }) });
  let result;
  try { result = await response.json(); } catch { throw new Error('Lumen 2 returned an unreadable response. Refresh the workspace and try again.'); }
  if (!response.ok) { const error = new Error(result.error || `Request failed (${response.status}).`); error.sessionId = result.sessionId; throw error; }
  return result;
}
async function refresh() {
  state.data = await api('/api/state');
  state.csrf = state.data.csrf;
  const savedMode = state.data.settings?.ecologyMode;
  if (savedMode && MODE_LABELS[savedMode]) {
    if (['ecology', 'mirror_ecology', 'mirrorfield_cdma'].includes(savedMode) && state.data.chat?.scale5p2mAvailable && !state.userPickedMode) {
      $('mode-select').value = 'scale_5p2m_h8';
    } else if (['ecology', 'mirror_ecology'].includes(savedMode) && state.data.chat?.mirrorfieldAvailable && !state.userPickedMode) {
      $('mode-select').value = 'mirrorfield_cdma';
    } else if (savedMode === 'ecology' && state.data.chat?.mirrorAvailable && !state.userPickedMode) {
      $('mode-select').value = 'mirror_ecology';
    } else {
      $('mode-select').value = savedMode;
    }
  }
  syncToolbarVisibility();
  renderAll();
}
function syncToolbarVisibility() {
  const mode = $('mode-select').value;
  const isCdma = ['scale_5p2m_h8', 'scale_1p7m_h8', 'mirrorfield_cdma'].includes(mode);
  const isMirror = mode === 'mirror_ecology';
  $('coherence-controls').classList.toggle('hidden', !(isCdma || isMirror));
  if ($('alignment-wrap')) $('alignment-wrap').classList.toggle('hidden', !isCdma);
  if ($('akorn-wrap')) $('akorn-wrap').classList.toggle('hidden', !isMirror);
}
function setView(view) {
  state.view = view;
  for (const section of document.querySelectorAll('.view')) section.classList.toggle('hidden', section.id !== `view-${view}`);
  for (const button of document.querySelectorAll('.nav-item')) {
    const active = button.dataset.view === view;
    button.classList.toggle('active', active);
    if (active) button.setAttribute('aria-current', 'page'); else button.removeAttribute('aria-current');
  }
  $('breadcrumb').textContent = `LUMEN 2 / ${view === 'chat' ? 'CONVERSATION' : view.toUpperCase()}`;
  $('page-title').textContent = titles[view] || 'Lumen 2';
}
function setBusy(busy) {
  state.busy = busy;
  const active = busy || Boolean(state.data?.activeRun);
  $('run-status').textContent = active ? 'Working' : 'Ready';
  $('run-status').classList.toggle('busy', active);
  const available = Boolean(state.data?.chat?.available);
  $('send').disabled = active || !available;
  $('stop').classList.toggle('hidden', !active);
  $('new-chat').disabled = busy;
  $('role-select').disabled = busy;
  $('mode-select').disabled = busy;
  $('hopfield-select').disabled = busy;
  $('akorn-select').disabled = busy;
  if ($('alignment-select')) $('alignment-select').disabled = busy;
  $('composer-hint').textContent = active ? 'Running local zero-PyTorch NumPy coherence ecology… You can stop at any time.' : available ? 'Saved locally in Lumen 2. Ctrl+Enter to send.' : state.data?.chat?.reason || 'Checking local checkpoints…';
}
function empty(container, text) { container.replaceChildren(node('p', 'empty', text)); }

function renderSessions() {
  const container = $('sessions');
  const sessions = [...(state.data.sessions || [])].reverse();
  container.replaceChildren();
  if (!sessions.length) return empty(container, 'Your Lumen 2 conversations will appear here.');
  for (const session of sessions) {
    const button = node('button', `session-button${session.id === state.sessionId ? ' selected' : ''}`, session.title || 'Conversation');
    button.type = 'button'; button.title = session.title || 'Conversation'; button.disabled = state.busy;
    button.addEventListener('click', () => loadSession(session.id).catch(error => notice(error.message)));
    container.append(button);
  }
}
async function loadSession(id) {
  const result = await api(`/api/session?id=${encodeURIComponent(id)}`);
  state.sessionId = id;
  state.messages = result.messages || [];
  if (['project', 'coding', 'personal', 'research'].includes(result.session?.role)) $('role-select').value = result.session.role;
  setView('chat'); renderMessages(); renderSessions();
}
function renderTelemetryBar(tel, mode) {
  const bar = node('div', 'telemetry-bar');
  bar.append(node('span', 'tel-pill', MODE_LABELS[mode] || mode || 'ecology'));
  if (tel && typeof tel === 'object') {
    const grMax = Number(tel.maxGr || 0), grMean = Number(tel.meanGr || 0);
    const gcMax = Number(tel.maxGc || 0), gcMean = Number(tel.meanGc || 0);
    const ptrMax = Number(tel.maxPtrMass || 0);
    const confMax = Number(tel.maxConflict || 0);
    if (tel.resonanceState) {
      const mCode = Number.isInteger(tel.activeMirrorId) ? ` · M${String(tel.activeMirrorId).padStart(2, '0')} @ Ring 0` : '';
      bar.append(node('span', 'tel-pill active-mirror', `gravity: ${tel.resonanceState}${mCode}`));
    }
    bar.append(node('span', `tel-pill${grMax > 0.01 ? ' active-rel' : ''}`, grMax > 0.01 ? `g_r mean ${grMean.toFixed(2)} · peak ${grMax.toFixed(2)}` : 'g_r 0.00 (exact silent)'));
    bar.append(node('span', `tel-pill${gcMax > 0.01 ? ' active-dlg' : ''}`, gcMax > 0.01 ? `g_c mean ${gcMean.toFixed(2)} · peak ${gcMax.toFixed(2)}` : 'g_c 0.00 (exact silent)'));
    if (ptrMax > 0.01) bar.append(node('span', 'tel-pill active-dlg', `Velathir ptr ${(ptrMax * 100).toFixed(0)}%`));
    if (tel.alignmentMode) {
      bar.append(node('span', `tel-pill ${tel.alignmentMode === 'aligned' ? 'active-coh' : 'active-conflict'}`, `CDMA: ${tel.alignmentMode} · N_eff ${Number(tel.meanNeff || 1).toFixed(2)}`));
    }
    if (tel.dualHadamard) bar.append(node('span', 'tel-pill active-coh', 'Dual-Hadamard T^64'));
    if (Number(tel.hopfieldSteps) > 0) bar.append(node('span', 'tel-pill active-coh', `Hopfield K=${tel.hopfieldSteps}`));
    if (Number(tel.akornSteps) > 0) bar.append(node('span', 'tel-pill active-coh', `Kuramoto S=${tel.akornSteps} · R=${Number(tel.meanKuramotoOrderR || 0).toFixed(2)}`));
    if (confMax > 0.25) bar.append(node('span', 'tel-pill active-conflict', `tie conflict ${confMax.toFixed(2)}`));
    if (tel.stoppedOnEot) bar.append(node('span', 'tel-pill active-eot', 'halted on <|end|>'));
  }
  return bar;
}
function renderMessages() {
  const container = $('messages'); container.replaceChildren();
  const messages = state.messages.filter(message => ['user', 'assistant'].includes(message.role) && (message.content || message.generation));
  if (!messages.length) {
    const welcome = node('div', 'welcome');
    welcome.append(
      node('div', 'welcome-symbol', '✦'),
      node('h2', '', 'Welcome to Lumen 2, Lance.'),
      node('p', '', '7-Shell Mirror Array Resonance Gravity + Dual-Space Hadamard Binding, Hopfield Roadblock Settling, and Kuramoto Oscillators inside ≤ 261,760 total parameters. Try an unseen name, a Mirror Array question, or a story!')
    );
    const suggestions = node('div', 'suggestions');
    for (const text of [
      'Hello, my name is Thalassa. What is your name?',
      'Are scientific facts carved in stone forever?',
      'What are the seven shells in the Mirror Array?',
      'Does the Crown rule in Lumaria?',
      'Can you check live weather tomorrow?',
    ]) {
      const button = node('button', '', text); button.type = 'button';
      button.addEventListener('click', () => { $('message-input').value = text; $('message-input').focus(); });
      suggestions.append(button);
    }
    welcome.append(suggestions); container.append(welcome); return;
  }
  for (const message of messages) {
    const article = node('article', `message ${message.role}${message.pending ? ' pending' : ''}`);
    const gen = message.generation;
    const display = gen ? message.content.trim() : message.content;
    const headingLabel = message.role === 'user' ? 'You' : `Lumen 2 · ${MODE_LABELS[gen?.ecologyMode] || 'local ecology'}`;
    article.append(node('div', 'message-heading', `${headingLabel}${message.createdAt ? ` · ${date(message.createdAt)}` : ''}`), node('div', 'message-content', display));
    if (gen && !display) article.append(node('p', 'subtle', 'This sample contained no displayable text. Its provenance is saved below.'));
    if (gen) {
      article.append(renderTelemetryBar(gen.telemetry, gen.ecologyMode));
      const details = node('details', 'message-sources');
      details.append(node('summary', '', 'Inspect provenance, orbital rings & per-organ telemetry'), node('pre', '', JSON.stringify(gen, null, 2)));
      article.append(details);
    }
    container.append(article);
  }
}

async function selectGravityState(grav, mirrorOverride = undefined) {
  state.gravMode = grav;
  if (mirrorOverride !== undefined) state.selectedMirrorId = mirrorOverride;
  if (grav === 'live') {
    state.customOrbit = null;
    renderMirrorCockpit();
    return;
  }
  const activeParam = state.selectedMirrorId !== null ? `&active=${state.selectedMirrorId}` : '';
  state.customOrbit = await api(`/api/mirror-array?state=${encodeURIComponent(grav)}${activeParam}`);
  renderMirrorCockpit();
}

function renderMirrorCockpit() {
  const ma = state.customOrbit || state.data?.mirrorArray;
  if (!ma) return;

  for (const btn of document.querySelectorAll('.grav-btn')) {
    btn.classList.toggle('active', btn.dataset.grav === state.gravMode);
  }

  const svg = $('orbit-svg');
  svg.replaceChildren();
  const cx = 280, cy = 280;
  const ringRadii = [0, 56, 92, 126, 160, 194, 226, 256];

  for (let r = 7; r >= 0; r--) {
    if (r === 0) {
      svg.append(svgEl('circle', { cx, cy, r: 24, class: 'orbit-ring-circle ring-0' }));
    } else {
      svg.append(svgEl('circle', { cx, cy, r: ringRadii[r], class: `orbit-ring-circle ring-${r}` }));
      const lbl = svgEl('text', { x: cx + 4, y: cy - ringRadii[r] + 10, class: 'orbit-ring-label' });
      lbl.textContent = `R${r}`;
      svg.append(lbl);
    }
  }

  const byRing = new Map();
  for (const m of ma.mirrors || []) {
    const rk = Number(m.dynamicRing ?? 4);
    if (!byRing.has(rk)) byRing.set(rk, []);
    byRing.get(rk).push(m);
  }

  const inspectedId = state.selectedMirrorId !== null ? state.selectedMirrorId : Number(ma.activeMirrorId ?? 6);
  for (const [rk, list] of byRing.entries()) {
    const rad = ringRadii[Math.min(Math.max(rk, 0), 7)];
    list.forEach((m, idx) => {
      const angle = rk === 0 ? -Math.PI / 2 : (-Math.PI / 2) + (2 * Math.PI * idx) / list.length + (rk * 0.28);
      const nx = rk === 0 ? cx : cx + rad * Math.cos(angle);
      const ny = rk === 0 ? cy : cy + rad * Math.sin(angle);
      const g = svgEl('g', {
        class: `mirror-svg-node pole-${m.pole}${m.legacyId === inspectedId ? ' selected' : ''}`,
        tabindex: '0',
        role: 'button',
        'aria-label': `${m.canonicalCode} ${m.legacyCode}: ${m.legacyTitle}`,
      });
      const titleEl = svgEl('title');
      titleEl.textContent = `${m.canonicalCode} (${m.legacyCode}) · ${m.legacyTitle} — Ring ${rk}`;
      const c = svgEl('circle', { cx: nx.toFixed(1), cy: ny.toFixed(1), r: rk === 0 ? 21 : 17 });
      const t1 = svgEl('text', { x: nx.toFixed(1), y: (ny - 2).toFixed(1), class: 'canon-lbl' });
      t1.textContent = m.canonicalCode;
      const t2 = svgEl('text', { x: nx.toFixed(1), y: (ny + 9).toFixed(1), class: 'leg-lbl' });
      t2.textContent = m.legacyCode;
      g.append(titleEl, c, t1, t2);
      const activate = () => {
        const nextGrav = state.gravMode === 'live' ? (ma.resonanceState || 'witness') : state.gravMode;
        selectGravityState(nextGrav, m.legacyId).catch(err => notice(err.message));
      };
      g.addEventListener('click', activate);
      g.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); activate(); } });
      svg.append(g);
    });
  }

  $('orbit-caption').textContent = `Active gravity: ${String(ma.resonanceState || 'witness').toUpperCase()} · Central Ring 0: M${String(ma.activeMirrorId ?? 6).padStart(2, '0')} · Click any mirror (M00–M18) to inspect & pull to Ring 0.`;

  const sel = (ma.mirrors || []).find(x => x.legacyId === inspectedId) || (ma.mirrors || [])[0];
  const canonCard = $('mirror-canon-card'); canonCard.replaceChildren();
  const desCard = $('mirror-designed-card'); desCard.replaceChildren();
  if (sel) {
    canonCard.append(
      node('span', 'layer-tag canon', 'Layer 1 & 2 · Recovered Canon'),
      node('h3', '', `${sel.legacyTitle}`),
      node('p', '', `Legacy Focus: ${sel.legacyFocus}`),
      node('p', '', `Consolidated Orbit: Shell ${sel.orbitId} (${sel.orbitLabel}) · Pole: ${sel.pole.toUpperCase()} (${sel.canonicalCode}, canonical pole #${sel.canonicalPoleId})`),
      node('p', '', `Fused Canonical Readout: ${sel.canonicalFocus}`),
      node('div', 'card-meta', `Namespace guard: legacy:${sel.legacyId} (${sel.legacyCode}) -> ${sel.canonicalCode} · Current Dynamic Ring: R${sel.dynamicRing}`)
    );
    const org = sel.designedOrgan || {};
    desCard.append(
      node('span', 'layer-tag designed', 'Layer 3 · Designed Neural & Coherence Mapping'),
      node('h3', '', `${org.shell || sel.shell} Shell → ${org.neuralModule || 'Ecology Module'}`),
      node('p', '', org.role || ''),
      node('div', 'card-meta', ma.layerSeparationNote || 'Designed neural routing kept strictly separate from recovered canon.')
    );
  }

  const wrap = $('shells-table-wrap'); wrap.replaceChildren();
  const table = node('table', 'comparison-table');
  const head = node('tr');
  ['Orbit', 'Recovered Shell', 'Inward', 'Outward', 'Legacy Grouped (0..18)', 'Designed Stage 12/13 Neural & Coherence Module'].forEach(h => head.append(node('th', '', h)));
  table.append(head);
  for (const s of ma.shells || []) {
    const tr = node('tr');
    tr.append(
      node('td', '', String(s.orbitId)),
      node('td', '', s.label),
      node('td', '', `O${s.orbitId}-I (#${s.inward})`),
      node('td', '', `O${s.orbitId}-O (#${s.outward})`),
      node('td', '', (s.legacy || []).map(i => `M${String(i).padStart(2, '0')}`).join(', ')),
      node('td', '', `${s.designedOrgan?.neuralModule || ''}: ${s.designedOrgan?.role || ''}`)
    );
    table.append(tr);
  }
  wrap.append(table);
}

function renderMemories() {
  const container = $('memories'); container.replaceChildren();
  if (!state.data.memories?.length) return empty(container, 'No reviewed memories yet. Add a note above.');
  for (const memory of [...state.data.memories].reverse()) {
    const card = node('article', 'card'); card.append(node('h3', '', memory.title), node('p', '', memory.text), node('div', 'card-meta', `Saved ${date(memory.createdAt)} · ${memory.authority || 'Reviewed memory'}`)); container.append(card);
  }
}
function renderTasks() {
  const container = $('tasks'); container.replaceChildren();
  if (!state.data.tasks?.length) return empty(container, 'No tasks yet. Start with one small, useful next step.');
  for (const task of [...state.data.tasks].sort((a, b) => (a.status === 'done') - (b.status === 'done'))) {
    const card = node('article', `card task-row${task.status === 'done' ? ' done' : ''}`);
    const button = node('button', '', task.status === 'done' ? '✓' : '○'); button.type = 'button';
    button.addEventListener('click', async () => { button.disabled = true; try { await api(`/api/tasks/${encodeURIComponent(task.id)}`, { method: 'PATCH', body: { status: task.status === 'done' ? 'open' : 'done' } }); await refresh(); } catch (error) { notice(error.message); button.disabled = false; } });
    card.append(button, node('span', 'task-title', task.title), node('span', 'card-meta', date(task.createdAt))); container.append(card);
  }
}
function renderLibrary() {
  const projects = $('projects'); projects.replaceChildren();
  if (!state.data.projects?.length) empty(projects, 'No folders registered. The source archive below is available independently.');
  for (const project of state.data.projects || []) { const card = node('article', 'card'); card.append(node('h3', '', project.name), node('code', '', project.path), node('div', 'card-meta', 'Read-only access')); projects.append(card); }
  const sources = $('sources'); sources.replaceChildren();
  $('source-count').textContent = `${state.data.sources?.length || 0} sources`;
  for (const source of state.data.sources || []) {
    const card = node('article', 'card'); card.append(node('h3', '', source.title), node('p', '', source.excerpt || 'Source snapshot'), node('code', '', source.path || ''), node('div', 'card-meta', `Captured ${date(source.capturedAt || source.createdAt)} · Reference material`));
    const details = node('details'); details.append(node('summary', '', 'Provenance'), node('pre', '', `Representation: ${source.representation || 'unknown'}\nAuthority: ${source.authority || 'reference only'}\nSHA-256: ${source.digest || 'unavailable'}`)); card.append(details); sources.append(card);
  }
  if (!state.data.sources?.length) empty(sources, 'No sources indexed yet.');
}
function renderSelf() {
  const container = $('self-model'); container.replaceChildren(); const self = state.data.self || {};
  const labels = { purpose: 'Purpose', continuity: 'Continuity', roles: 'Ways we work together', principles: 'Principles', capabilities: 'Current capabilities', limits: 'Current limits', experience: 'Self-model and experience' };
  for (const [key, title] of Object.entries(labels)) {
    if (!self[key]) continue;
    const card = node('article', 'card'); card.append(node('h3', '', title));
    if (Array.isArray(self[key])) { const list = node('ul'); self[key].forEach(item => list.append(node('li', '', item))); card.append(list); } else card.append(node('p', '', self[key]));
    container.append(card);
  }
}
async function decide(proposal, action, button) {
  button.disabled = true;
  try { await api(`/api/proposals/${encodeURIComponent(proposal.id)}/${action}`, { method: 'POST', body: action === 'approve' ? { digest: proposal.digest } : {} }); await refresh(); notice(action === 'approve' ? 'Proposal applied.' : 'Proposal rejected.', true); }
  catch (error) { notice(error.message); button.disabled = false; }
}
function renderActivity() {
  const proposals = $('proposals'); proposals.replaceChildren();
  const ordered = [...(state.data.proposals || [])].sort((a, b) => (b.status === 'pending') - (a.status === 'pending'));
  for (const proposal of ordered) {
    const card = node('article', 'card'); card.append(node('h3', '', proposal.title || 'Proposal'), node('div', 'card-meta', `${proposal.kind || 'Proposal'} · ${proposal.status || 'unknown'} · ${date(proposal.createdAt)}`));
    card.append(node('pre', '', proposal.text || ''), node('code', '', proposal.digest || 'Unavailable'));
    if (proposal.status === 'pending') {
      const actions = node('div', 'card-actions');
      const approve = node('button', 'primary', 'Approve'); const reject = node('button', 'quiet', 'Reject');
      approve.type = reject.type = 'button';
      approve.addEventListener('click', () => decide(proposal, 'approve', approve)); reject.addEventListener('click', () => decide(proposal, 'reject', reject)); actions.append(approve, reject); card.append(actions);
    }
    proposals.append(card);
  }
  if (!ordered.length) empty(proposals, 'No proposals waiting.');
  const events = $('events'); events.replaceChildren();
  for (const event of [...(state.data.events || [])].reverse()) {
    const card = node('article', 'card'); card.append(node('h3', '', String(event.type || 'Event').replaceAll('_', ' ')), node('div', 'card-meta', date(event.createdAt)));
    const details = node('details'); details.append(node('summary', '', 'Recorded details'), node('pre', '', JSON.stringify(event, null, 2))); card.append(details); events.append(card);
  }
  if (!state.data.events?.length) empty(events, 'No recorded activity yet.');
}
function renderContext() {
  const chat = state.data.chat || {};
  const mode = $('mode-select').value || state.data.settings?.ecologyMode || 'ecology';
  $('model-label').textContent = MODE_LABELS[mode] || chat.label || 'Lumen 2 · Ecology';
  const modeReady = mode === 'scale_5p2m_h8' ? chat.scale5p2mAvailable
    : mode === 'scale_1p7m_h8' ? chat.scale1p7mAvailable
    : mode === 'mirrorfield_cdma' ? chat.mirrorfieldAvailable
    : mode === 'mirror_ecology' ? chat.mirrorAvailable
    : chat.available;
  const modeErr = mode === 'scale_5p2m_h8' ? chat.scale5p2mReason
    : mode === 'scale_1p7m_h8' ? chat.scale1p7mReason
    : mode === 'mirrorfield_cdma' ? chat.mirrorfieldReason
    : mode === 'mirror_ecology' ? chat.mirrorReason
    : chat.reason;
  $('model-feedback').textContent = modeReady ? 'Verified SHA-256 · Zero-PyTorch float64 NumPy ready.' : modeErr || 'Checkpoint training or unavailable.';

  const ma = state.data.mirrorArray;
  $('mini-orbit-badge').textContent = ma
    ? `Resonance: ${String(ma.resonanceState || 'witness').toUpperCase()} · Ring 0: M${String(ma.activeMirrorId ?? 6).padStart(2, '0')}`
    : 'Resonance: WITNESS · Ring 0: M06';

  const ledgerBox = $('organ-ledger'); ledgerBox.replaceChildren();
  const s5Led = chat.scale5p2mLedger;
  const s1Led = chat.scale1p7mLedger;
  const mfLed = chat.mirrorfieldLedger;
  const mLed = chat.mirrorLedger;
  const s11Led = chat.ledger || { sharedVocab: 146136, storyBackbone: 86405, relationalSpecialist: 11983, dialogueSpecialist: 15786, totalParameters: 260310 };
  const scLed = mode === 'scale_5p2m_h8' ? s5Led : mode === 'scale_1p7m_h8' ? s1Led : null;
  const rows = scLed ? [
    ['Shell 1 BPE-4096 Vocab', scLed.shell1_RootVocab],
    ['Shells 2–3 Multi-Layer BB', scLed.shell2_3_CoherenceForgeBackbone],
    ['Shell 4 H_8 CDMA Rel', (scLed.shell4_TranslationRelationalBase || 0) + (scLed.mirrorfieldH8FoldParams || 0)],
    ['H_8 Spreading Codes', scLed.cdmaH8SpreadingCodeParams || 0],
    ['Shell 5 Velathir + Epist', scLed.shell5_VanguardDialogue],
    ['Total Scaled Parameters', scLed.totalParameters],
  ] : mode === 'mirrorfield_cdma' && mfLed ? [
    ['Shell 1 Root Vocab', mfLed.shell1_RootVocab],
    ['Shells 2–3 Backbone', mfLed.shell2_3_CoherenceForgeBackbone],
    ['Shell 4 Mirrorfield Rel', (mfLed.shell4_TranslationRelationalBase || 0) + (mfLed.mirrorfieldFoldRecruitmentParams || 0)],
    ['CDMA Spreading Codes', mfLed.cdmaSpreadingCodeParams || 0],
    ['Shell 5 Velathir Ptr', mfLed.shell5_VanguardDialogue],
    ['Total (≤ 261,760)', mfLed.totalParameters],
  ] : mode === 'mirror_ecology' && mLed ? [
    ['Shell 1 Root Vocab', mLed.shell1_RootVocab],
    ['Shells 2–3 Backbone', mLed.shell2_3_CoherenceForgeBackbone],
    ['Shell 4 Coherence Rel', (mLed.shell4_TranslationRelational || 0) + (mLed.kuramotoOscillatorParams || 0)],
    ['Shell 5 Velathir Ptr', mLed.shell5_VanguardDialogue],
    ['Shells 6–7 Router', mLed.shell6_7_EmergenceCrownRouter || 0],
    ['Total (≤ 261,760)', mLed.totalParameters],
  ] : [
    ['Shared Vocab (BPE+Char)', s11Led.sharedVocab],
    ['Story Backbone', s11Led.storyBackbone],
    ['Relational Organ', s11Led.relationalSpecialist],
    ['Dialogue + Pointer', s11Led.dialogueSpecialist],
    ['Total (≤ 261,760)', s11Led.totalParameters],
  ];
  for (const [label, val] of rows) {
    const row = node('div', 'organ-row');
    row.append(node('span', '', label), node('code', '', Number(val).toLocaleString()));
    ledgerBox.append(row);
  }
  const counts = $('counts'); counts.replaceChildren();
  for (const [label, count] of [['Conversations', state.data.sessions?.length || 0], ['Memories', state.data.memories?.length || 0], ['Sources', state.data.sources?.length || 0], ['Open tasks', (state.data.tasks || []).filter(t => t.status !== 'done').length]]) {
    const item = node('div'); item.append(node('span', 'count-value', count), node('span', 'count-label', label)); counts.append(item);
  }
  const pending = (state.data.proposals || []).filter(p => p.status === 'pending').length;
  $('pending-count').textContent = String(pending); $('pending-summary').textContent = pending ? `${pending} proposal(s) waiting.` : 'No pending proposals.';
  setBusy(state.busy);
}

function renderModelLab() {
  const container = $('model-lab'); container.replaceChildren();
  const scBench = state.data.scaleBenchmark;
  const mfBench = state.data.mirrorfieldBenchmark;
  const cohBench = state.data.coherenceBenchmark;
  const bench = state.data.ecologyBenchmark;
  const chat = state.data.chat || {};

  const ledgerCard = node('article', 'card');
  ledgerCard.append(
    node('h2', '', 'Verified Multi-Scale & 261K Wind-Tunnel Provenance Ledger'),
    node('p', '', 'Stage 15 scales the verified 7-Shell + H_8 CDMA Cognitive Ecology cleanly to 1.68M and 4.80M parameters on 11.98 MB of verified encyclopedic ([REF]) and natural conversational-flow ([FLOW]) corpora, alongside our strict <= 261,760-parameter wind-tunnel models.'),
    node('p', 'card-meta', `Stage 15 4.8M SHA-256: ${chat.scale5p2mSha256 || 'pending'} · Stage 14 CDMA SHA-256: ${chat.mirrorfieldSha256 || 'pending'} · Stage 13 Mirror SHA-256: ${chat.mirrorSha256 || 'pending'}`)
  );
  container.append(ledgerCard);

  if (scBench?.rungs) {
    const scCard = node('article', 'card');
    scCard.append(
      node('h2', '', 'Stage 15 Multi-Scale Verified Epistemic + H_8 CDMA Ecology (1.7M & 4.8M)'),
      node('p', '', 'Trained on curated Wikimedia Wikipedia ([REF]), textbooks/code/Lumaria docs ([REF]), SmolTalk everyday-conversations ([FLOW] rhythm only), and Epistemic Revisability dialogues ([EPISTEMIC]).')
    );
    const scTable = node('table', 'comparison-table');
    const scHead = node('tr');
    ['Rung', 'Params', 'Wiki / GDocs / Flow', 'Story / OOD8', 'TwoLoc 48', 'SwapClause / Role', 'ZeroName / Canon / Epist', 'CPU NumPy'].forEach(h => scHead.append(node('th', '', h)));
    scTable.append(scHead);
    for (const [rKey, row] of Object.entries(scBench.rungs)) {
      const tr = node('tr');
      const ng = row.numpyGeneration || {};
      tr.append(
        node('td', '', rKey),
        node('td', '', Number(row.ledger?.totalParameters || 0).toLocaleString()),
        node('td', '', `${Number(row.wikiRefDevLoss || 0).toFixed(3)} / ${Number(row.lumariaGdocsDevLoss || 0).toFixed(3)} / ${Number(row.conversationalFlowDevLoss || 0).toFixed(3)}`),
        node('td', '', `${Number(row.wholeStory69476Loss || 0).toFixed(3)} / ${Number(row.eightTextDiagnosticMeanLoss || 0).toFixed(3)}`),
        node('td', '', `${row.astraTwoLoc48Strict}/48 (Own ${row.stage5Owner12Strict}/12)`),
        node('td', '', `${row.swappedClauses?.astraTwoLoc48Strict}/48 · ${row.swappedRoles?.astraTwoLoc48Strict}/48`),
        node('td', '', `${ng.zeroCorpusNameCopy4}/4 · ${ng.mirrorCanonPass4}/4 · ${ng.epistemicRevisabilityPass4}/4`),
        node('td', '', `${Number(ng.numpyMsPerToken || 0).toFixed(1)} ms/tok`)
      );
      scTable.append(tr);
    }
    scCard.append(scTable);
    container.append(scCard);
  }

  if (mfBench?.summaryByCondition) {
    const mfCard = node('article', 'card');
    mfCard.append(
      node('h2', '', `Stage 14 Mirrorfield Coherent Folding v0.1 — 3-Arm Neural CDMA Ladder (${(mfBench.seeds || []).join(', ')})`),
      node('p', '', 'Exact parameter-matched (261,525 params) falsification of Periodic Control (m1) vs. Non-Periodic Quasiperiodic Field (m2) vs. Walsh-Hadamard CDMA Coherent Fold (m3 & m4+GDocs), plus zero-training reference-code misalignment diagnostics.')
    );
    const mfTable = node('table', 'comparison-table');
    const mfHead = node('tr');
    ['Arm / Condition', 'Params', 'Story / OOD8', 'TwoLoc 48 (S1 | S2)', 'Stage5 Own 12', 'Swapped / Unaligned (0-Train)', 'Fwd/Inv Recruitment', 'Copy4 / ZC4 / Canon4'].forEach(h => mfHead.append(node('th', '', h)));
    mfTable.append(mfHead);
    for (const [cName, row] of Object.entries(mfBench.summaryByCondition)) {
      const tr = node('tr');
      const misStr = row.swappedCodes_twoLoc48
        ? `Swap ${(row.swappedCodes_twoLoc48 || []).join('/')} (Own ${(row.swappedCodes_stage5Own12 || []).join('/')}) · Unalign ${(row.unalignedPerm_twoLoc48 || []).join('/')}`
        : 'Uncoded bus';
      tr.append(
        node('td', '', cName),
        node('td', '', Number(row.parameters || 0).toLocaleString()),
        node('td', '', `${Number(row.wholeStoryMean || 0).toFixed(4)} / ${Number(row.eightTextDiagMean || 0).toFixed(4)}`),
        node('td', '', `${(row.twoLoc48Strict || []).join('/')} (gap ${Number(row.sentBalanceGapMean || 0).toFixed(1)})`),
        node('td', '', `${(row.stage5Own12Strict || []).join('/')} (${Number(row.stage5Own12ShiftMean || 0).toFixed(2)})`),
        node('td', '', misStr),
        node('td', '', `${(Number(row.locQueryFwdShareMean || 0) * 100).toFixed(0)}% / ${(Number(row.ownQueryInvShareMean || 0) * 100).toFixed(0)}%`),
        node('td', '', `${(row.unseenNameCopy4 || []).join('/')} · ${(row.zeroCorpusNameCopy4 || []).join('/')} · ${(row.mirrorCanonPass4 || []).join('/')}`)
      );
      mfTable.append(tr);
    }
    mfCard.append(mfTable);
    container.append(mfCard);
  }

  if (cohBench?.summaryByCondition) {
    const cCard = node('article', 'card');
    cCard.append(
      node('h2', '', `Stage 12/13 Coherence & Mirror Array 3-Seed Ablation (${(cohBench.seeds || []).join(', ')})`),
      node('p', '', 'Strict one-variable-at-a-time falsification sharing an identical frozen TinyStories backbone per seed (c0–c4), followed by the unified Google Docs + Mirror Array champion (c5).')
    );
    const table = node('table', 'comparison-table');
    const head = node('tr');
    ['Condition', 'Params', 'Story Loss', 'GDocs Dev', 'TwoLoc 48', 'Stage5 Own 12', 'Zero-Corpus Copy 4', 'Mirror Canon 4', 'Max Chat g_r'].forEach(h => head.append(node('th', '', h)));
    table.append(head);
    for (const [cName, row] of Object.entries(cohBench.summaryByCondition)) {
      const tr = node('tr');
      tr.append(
        node('td', '', cName),
        node('td', '', Number(row.parameters || 0).toLocaleString()),
        node('td', '', Number(row.wholeStoryMean || 0).toFixed(4)),
        node('td', '', Number(row.lumariaGdocsDevMean || 0).toFixed(4)),
        node('td', '', `${(row.twoLoc48Strict || []).join('/')} (${Number(row.twoLoc48ShiftMean || 0).toFixed(2)})`),
        node('td', '', `${(row.stage5Own12Strict || []).join('/')} (${Number(row.stage5Own12ShiftMean || 0).toFixed(2)})`),
        node('td', '', `${(row.zeroCorpusNameCopy4 || []).join('/')} / 4`),
        node('td', '', `${(row.mirrorCanonPass4 || []).join('/')} / 4`),
        node('td', '', (row.crossOrganChatMaxGr || []).map(v => Number(v).toFixed(2)).join('/'))
      );
      table.append(tr);
    }
    cCard.append(table);
    container.append(cCard);
  }

  if (bench?.summaryByMode) {
    const tableCard = node('article', 'card');
    tableCard.append(
      node('h2', '', `Stage 11 Baseline Comparison (${(bench.seeds || []).join(', ')})`),
      node('p', '', 'Option 1 (Shared-Vocabulary 3-Organ Ecology) vs Option 3 (Distilled Single-Model Student).')
    );
    const table = node('table', 'comparison-table');
    const head = node('tr');
    ['Mode', 'Params', 'Story Loss', 'Story Silence', 'TwoLoc 48', 'Stage5 Own 12', 'Unfam Own 12', 'Unseen Chat Copy'].forEach(h => head.append(node('th', '', h)));
    table.append(head);
    for (const [mName, row] of Object.entries(bench.summaryByMode)) {
      const tr = node('tr');
      tr.append(
        node('td', '', mName),
        node('td', '', Number(row.parameters || 0).toLocaleString()),
        node('td', '', Number(row.wholeStoryMean || 0).toFixed(4)),
        node('td', '', row.storySilenceGrPct != null ? `g_r ${row.storySilenceGrPct.toFixed(1)}% · g_c ${row.storySilenceGcPct.toFixed(1)}%` : 'Single model'),
        node('td', '', `${(row.twoLoc48Strict || []).join('/')} (${Number(row.twoLoc48ShiftMean || 0).toFixed(2)})`),
        node('td', '', `${(row.stage5Own12Strict || []).join('/')} (${Number(row.stage5Own12ShiftMean || 0).toFixed(2)})`),
        node('td', '', `${(row.unfamOwn12Strict || []).join('/')} (${Number(row.unfamOwn12ShiftMean || 0).toFixed(2)})`),
        node('td', '', `${(row.dialoguePass6 || []).join('/')} / 6`)
      );
      table.append(tr);
    }
    tableCard.append(table);
    container.append(tableCard);
  }
}

function renderContinuity() {
  const container = $('context-history'); container.replaceChildren();
  const context = state.data.context || {};
  renderCycles(context.cycles || []);
  for (const item of [...(context.handoffs || [])].reverse()) {
    const card = node('article', 'card');
    card.append(node('h3', '', `${item.role}: ${item.task}`), node('p', '', `Completed: ${item.completed}`), node('p', '', `Next: ${item.next}`), node('p', 'card-meta', date(item.createdAt)));
    container.append(card);
  }
}
function setBraidBusy(busy) {
  state.braidBusy = busy;
  $('braid-panel').setAttribute('aria-busy', String(busy));
  document.querySelectorAll('[data-braid-action]').forEach(button => { button.disabled = busy || !state.data?.braid; });
  $('braid-create').textContent = busy ? 'Checking and saving…' : 'Create protected snapshot';
}
function braidDetails(items) {
  const details = node('details');
  details.append(node('summary', '', 'Saved identifiers and checks'));
  for (const [label, value] of items) if (value !== undefined && value !== null) details.append(node('p', 'card-meta', label), node('code', '', value));
  return details;
}
async function braidAction(endpoint, message) {
  if (state.braidBusy) return;
  setBraidBusy(true); notice('');
  try { await api(endpoint, { method: 'POST' }); await refresh(); notice(message, true); }
  catch (error) { notice(error.message); }
  finally { setBraidBusy(false); }
}
function renderBraid() {
  const braid = state.data.braid;
  const snapshots = $('braid-snapshots'), recoveries = $('braid-recoveries');
  snapshots.replaceChildren(); recoveries.replaceChildren();
  if (!braid) return;
  const saved = braid.snapshots || [], recovered = braid.recoveries || [];
  $('braid-status').textContent = `${saved.length} saved snapshot${saved.length === 1 ? '' : 's'} · 3-of-5 GF(256) erasure coding.`;
  if (!saved.length) empty(snapshots, 'Create a snapshot to protect the records currently saved in Lumen 2.');
  for (const snapshot of [...saved].reverse().slice(0, 4)) {
    const card = node('article', 'card braid-snapshot');
    card.append(node('h3', '', `Snapshot · ${date(snapshot.createdAt)}`), node('p', 'card-meta', `${Number(snapshot.recordCount || 0).toLocaleString()} records · ${Number(snapshot.bytes || 0).toLocaleString()} bytes`));
    const actions = node('div', 'card-actions');
    const button = node('button', 'quiet', 'Verify and recover'); button.type = 'button'; button.dataset.braidAction = 'recover';
    button.addEventListener('click', () => braidAction(`/api/braid/${encodeURIComponent(snapshot.id)}/recover`, 'Recovered and verified an exact copy.'));
    actions.append(button); card.append(actions, braidDetails([['Snapshot ID', snapshot.id], ['Data SHA-256', snapshot.digest], ['Manifest SHA-256', snapshot.manifestDigest]]));
    snapshots.append(card);
  }
  if (!recovered.length) empty(recoveries, 'No recovered copies yet.');
  for (const recovery of [...recovered].reverse().slice(0, 3)) {
    const card = node('article', 'card braid-recovery');
    card.append(node('h3', '', `Exact copy recovered · ${date(recovery.createdAt)}`));
    const actions = node('div', 'card-actions');
    const download = node('a', 'braid-download', 'Download recovered records');
    download.href = `/api/braid/recovery/${encodeURIComponent(recovery.id)}`;
    download.download = `lumen2-braid-${recovery.id}.json`;
    actions.append(download); card.append(actions);
    recoveries.append(card);
  }
  setBraidBusy(state.braidBusy);
}
function showContextPacket(result, historical = false) {
  const card = node('article', 'card');
  card.append(node('h3', '', `${historical ? 'Saved snapshot' : 'Working context saved'} · ${result.bytes.toLocaleString()} bytes`), node('p', '', result.packet.task));
  const details = node('details'); details.append(node('summary', '', 'Inspect packet JSON'), node('pre', '', JSON.stringify(result.packet, null, 2))); card.append(details);
  $('context-output').replaceChildren(card);
}
function renderCycles(cycles) {
  const container = $('context-cycles'); container.replaceChildren();
  const active = cycles.filter(item => item.state === 'active').length;
  $('cycle-count').textContent = `${active} of 4 role slots active`;
  if (!cycles.length) return empty(container, 'Build a packet above to start a context loop.');
  for (const item of [...cycles].reverse()) {
    const card = node('article', `card${item.state === 'active' ? ' cycle-active' : ''}`);
    card.append(node('h3', '', `${item.role} · ${item.state === 'active' ? 'Working context' : 'Saved on disk'}`), node('p', '', item.task), node('p', 'card-meta', `${date(item.createdAt)} · ${item.bytes.toLocaleString()} bytes`));
    const actions = node('div', 'card-actions');
    const viewBtn = node('button', 'quiet', 'View'); viewBtn.type = 'button';
    viewBtn.addEventListener('click', async () => { try { showContextPacket(await api(`/api/context?id=${encodeURIComponent(item.id)}`), true); } catch (e) { notice(e.message); } });
    actions.append(viewBtn); card.append(actions); container.append(card);
  }
}
function renderAll() {
  renderSessions(); renderMirrorCockpit(); renderMemories(); renderTasks(); renderLibrary();
  renderSelf(); renderActivity(); renderContext(); renderModelLab(); renderContinuity(); renderBraid();
}

document.querySelectorAll('.nav-item').forEach(button => button.addEventListener('click', () => setView(button.dataset.view)));
document.querySelectorAll('.grav-btn').forEach(btn => btn.addEventListener('click', () => {
  if (btn.dataset.grav === 'live') state.selectedMirrorId = null;
  selectGravityState(btn.dataset.grav).catch(err => notice(err.message));
}));
$('review-proposals').addEventListener('click', () => setView('activity'));
$('open-model-lab').addEventListener('click', () => setView('model'));
$('open-mirror-cockpit').addEventListener('click', () => setView('mirrors'));
$('braid-create').addEventListener('click', () => braidAction('/api/braid/snapshot', 'Protected 3-of-5 snapshot saved.'));
$('new-chat').addEventListener('click', () => { state.sessionId = null; state.messages = []; setView('chat'); renderMessages(); renderSessions(); $('message-input').value = ''; $('message-input').focus(); notice(''); });
$('refresh-state').addEventListener('click', async () => { try { await refresh(); if (state.sessionId && !state.busy) await loadSession(state.sessionId); notice('Workspace refreshed.', true); } catch (error) { notice(error.message); } });
$('mode-select').addEventListener('change', async () => {
  state.userPickedMode = true;
  syncToolbarVisibility();
  try {
    await api('/api/mode', { method: 'POST', body: { ecologyMode: $('mode-select').value } });
    await refresh();
    notice(`Active mode switched to ${MODE_LABELS[$('mode-select').value]}.`, true);
  } catch (error) { notice(error.message); }
});
$('chat-form').addEventListener('submit', async event => {
  event.preventDefault(); if (state.busy || state.data?.activeRun) return;
  const input = $('message-input'); const message = input.value.trim(); if (!message) return;
  const chosenMode = $('mode-select').value;
  if (chosenMode === 'scale_5p2m_h8' && !state.data?.chat?.scale5p2mAvailable) {
    return notice(state.data?.chat?.scale5p2mReason || 'Stage 15 4.8M checkpoint is still installing.');
  }
  if (chosenMode === 'scale_1p7m_h8' && !state.data?.chat?.scale1p7mAvailable) {
    return notice(state.data?.chat?.scale1p7mReason || 'Stage 15 1.7M checkpoint is still installing.');
  }
  if (chosenMode === 'mirrorfield_cdma' && !state.data?.chat?.mirrorfieldAvailable) {
    return notice(state.data?.chat?.mirrorfieldReason || 'Stage 14 Mirrorfield CDMA checkpoint is still installing.');
  }
  if (chosenMode === 'mirror_ecology' && !state.data?.chat?.mirrorAvailable) {
    return notice(state.data?.chat?.mirrorReason || 'Stage 12/13 Coherence + Mirror checkpoint is still installing.');
  }
  if (!state.data?.chat?.available) return notice(state.data?.chat?.reason || 'Local ecology checkpoint is unavailable.');
  notice(''); setBusy(true);
  const previousMessages = [...state.messages]; state.messages.push({ role: 'user', content: message, pending: true }); renderMessages(); renderSessions();
  try {
    const hVal = $('hopfield-select').value;
    const aVal = $('akorn-select').value;
    const alignVal = $('alignment-select') ? $('alignment-select').value : 'aligned';
    const body = {
      ...(state.sessionId ? { sessionId: state.sessionId } : {}),
      message,
      role: $('role-select').value,
      ecologyMode: chosenMode,
      ...(['mirror_ecology', 'mirrorfield_cdma', 'scale_5p2m_h8', 'scale_1p7m_h8'].includes(chosenMode) && hVal !== '' ? { hopfieldSteps: Number(hVal) } : {}),
      ...(chosenMode === 'mirror_ecology' && aVal !== '' ? { akornSteps: Number(aVal) } : {}),
      ...(['mirrorfield_cdma', 'scale_5p2m_h8', 'scale_1p7m_h8'].includes(chosenMode) ? { alignmentMode: alignVal } : {}),
    };
    const result = await api('/api/chat', { method: 'POST', body });
    state.sessionId = result.sessionId; input.value = '';
    if (state.gravMode === 'live') state.customOrbit = null;
    if (state.sessionId) await loadSession(state.sessionId); else { state.messages.push(result.message); renderMessages(); }
    await refresh();
  } catch (error) {
    notice(error.message); input.value = message; state.messages = previousMessages;
    if (error.sessionId) { state.sessionId = error.sessionId; try { await loadSession(error.sessionId); } catch {} } else renderMessages();
    try { await refresh(); } catch {}
  } finally { setBusy(false); renderSessions(); input.focus(); }
});
$('message-input').addEventListener('keydown', event => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); $('chat-form').requestSubmit(); } });
$('stop').addEventListener('click', async () => { $('stop').disabled = true; try { await api('/api/stop', { method: 'POST' }); $('run-status').textContent = 'Stopping'; notice('Stop requested.', true); if (!state.busy) await refresh(); } catch (error) { notice(error.message); } finally { $('stop').disabled = false; } });

function bindForm(id, endpoint, values, after) {
  $(id).addEventListener('submit', async event => {
    event.preventDefault(); const button = $(id).querySelector('button[type="submit"]'); button.disabled = true;
    try { await api(endpoint, { method: 'POST', body: values() }); $(id).reset(); await refresh(); notice(after, true); }
    catch (error) { notice(error.message); }
    finally { button.disabled = false; }
  });
}
bindForm('memory-form', '/api/memory', () => ({ title: $('memory-title').value, text: $('memory-text').value }), 'Memory saved locally.');
bindForm('task-form', '/api/tasks', () => ({ title: $('task-title').value }), 'Task added.');
bindForm('project-form', '/api/projects', () => ({ name: $('project-name').value, path: $('project-path').value }), 'Project registered with read-only access.');
bindForm('handoff-form', '/api/handoff', () => ({ role: $('context-role').value, task: $('context-task').value, completed: $('handoff-completed').value, next: $('handoff-next').value, openQuestions: $('handoff-questions').value }), 'Handoff saved.');
$('context-form').addEventListener('submit', async event => {
  event.preventDefault(); const button = $('context-form').querySelector('button'); button.disabled = true;
  try {
    const result = await api('/api/context', { method: 'POST', body: { role: $('context-role').value, task: $('context-task').value, maxBytes: Number($('context-budget').value) } });
    showContextPacket(result); await refresh(); notice('Context packet saved locally.', true);
  } catch (error) { notice(error.message); }
  finally { button.disabled = false; }
});
renderMessages(); setBusy(false);
refresh().catch(error => { notice(`Could not load Lumen 2: ${error.message}`); $('run-status').textContent = 'Unavailable'; });
