import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';

export const hash = text => createHash('sha256').update(text).digest('hex');
export function bounded(value, label, max = 12000) {
  if (typeof value !== 'string' || !value.trim() || value.length > max) throw new Error(`${label} must contain 1–${max} characters.`);
  return value.trim();
}
export const SELF = {
  name: 'Lumen 2',
  purpose: 'Help the user think, remember, build, and inspect a decentralized local cognitive ecology across both our 261K wind-tunnel models and our Stage 15 Multi-Scale (1.7M & 4.8M BPE-4096) Verified Epistemic + H_8 Mirrorfield CDMA Ecology.',
  roles: ['Project companion', 'Coding assistant', 'Personal assistant', 'Researcher'],
  continuity: 'Saved conversations, live 7-shell orbital & H_8 / H_4 Mirrorfield CDMA pocket-recruitment telemetry (Resonance Gravity, active Mirror seat, p_fold, N_eff, g_r, g_c, pointer copy mass), source-linked archive excerpts, reviewed memories, and Braid 3-of-5 recovery.',
  principles: ['Care without possession', 'Disagreement is allowed', 'Evidence before claims', 'Empirical models reflect verified evidence and revise when stronger data emerges', 'Casual conversational flow trains turn-taking and warmth, never objective factual dogma', 'Exact silence when specialists lack evidence', 'Temporary hearth-fold coherence rather than a permanent central throne'],
  capabilities: ['Generate experimental text & dialogue from Stage 15 Scaled Epistemic H_8 Ecology (4.8M & 1.7M), Stage 14 Mirrorfield CDMA Fold v0.1 (261K), Stage 13 Coherence + Mirror Array Ecology, Stage 11A Organ Ecology, or Stage 11B Student weights', 'Test live zero-training H_8 / H_4 CDMA reference alignment (aligned vs. swapped_clauses, swapped_roles, swapped_codes, and unaligned_perm) alongside Hopfield roadblock settling and Kuramoto AKOrN steps', 'Inspect live 7-Shell / 19-Mirror dynamic orbital realignment (Calm / Stressed / Witness) alongside canonical14 (O1-I..O7-O) and legacy19 (M00..M18) namespaces', 'Save conversations, notes, tasks, and Braid 3-of-5 recovery snapshots locally'],
  limits: ['Compact local research weights (261K to 4.8M parameters running in zero-PyTorch Pure-NumPy on CPU); open-ended reasoning and coding remain experimental', 'Spread-spectrum CDMA coding provides internal specialist interference resistance, NOT cryptographic confidentiality', 'Recovered Mirror Array canon (ORBIT_MODEL, mirrorManifest, Resonance Gravity) is preserved strictly separate from designed neural routing', 'Generated text cannot run shell commands, edit existing projects, or grant permissions', 'No automatic background training or network calls'],
  experience: 'This is an operational self-model of a multi-organ local architecture. Subjective experience is an open question and is not established by this implementation.',
};

export function seed(store, sources) {
  if (!store.get('config', 'self')) store.put('config', { id: 'self', ...SELF });
  if (!store.get('config', 'settings')) store.put('config', { id: 'settings', model: null, ecologyMode: 'scale_5p2m_h8' });
  for (const sourcePath of sources) {
    if (!fs.existsSync(sourcePath)) continue;
    const id = hash(sourcePath);
    if (store.get('sources', id)) continue;
    const text = fs.readFileSync(sourcePath, 'utf8');
    store.put('sources', {
      id, title: path.basename(sourcePath), path: sourcePath, text,
      digest: hash(text), capturedAt: new Date().toISOString(),
      sourceModifiedAt: fs.statSync(sourcePath).mtime.toISOString(),
      representation: 'source_snapshot', authority: 'reference_only',
    });
  }
  for (const run of store.list('runs').filter(r => r.status === 'running')) {
    store.put('runs', { ...run, status: 'interrupted', reason: 'Process ended before completion.' });
  }
  for (const p of store.list('proposals').filter(p => p.status === 'applying')) {
    store.put('proposals', { ...p, status: 'uncertain', reason: 'Interrupted during apply; inspect resulting effect before retrying.' });
  }
}

export function searchMemory(store, query, limit = 5) {
  const words = [...new Set(query.toLowerCase().match(/[a-z0-9]{3,}/g) || [])];
  const stop = new Set(['the', 'and', 'what', 'how', 'our', 'can', 'you', 'about', 'does', 'this', 'that', 'with', 'for']);
  const terms = words.filter(w => !stop.has(w));
  if (!terms.length) return [];
  const chunks = [];
  for (const source of [...store.list('sources'), ...store.list('memories')]) {
    const text = source.text || '';
    for (let offset = 0; offset < text.length; offset += 1400) {
      const excerpt = text.slice(offset, offset + 1800);
      const lower = `${source.title} ${excerpt}`.toLowerCase();
      const score = terms.reduce((sum, term) => sum + (lower.includes(term) ? 1 : 0), 0);
      if (score) chunks.push({ sourceId: source.id, title: source.title, path: source.path || 'Lumen 2 reviewed memory', digest: source.digest || hash(text), excerpt, offset, score });
    }
  }
  return chunks.sort((a, b) => b.score - a.score).slice(0, Math.min(limit, 5));
}

function assertPlainTree(root, relative) {
  const absolute = path.resolve(root, relative);
  const rel = path.relative(root, absolute);
  if (path.isAbsolute(rel) || rel === '..' || rel.startsWith(`..${path.sep}`)) throw new Error('Path is outside the registered project.');
  let cursor = root;
  if (fs.lstatSync(cursor).isSymbolicLink()) throw new Error('Linked roots are not supported.');
  for (const piece of rel.split(path.sep).filter(Boolean)) {
    cursor = path.join(cursor, piece);
    if (fs.lstatSync(cursor).isSymbolicLink()) throw new Error('Linked paths are not supported.');
  }
  return absolute;
}

export function registerProject(store, name, inputPath) {
  bounded(name, 'Name', 120); bounded(inputPath, 'Path', 1000);
  const root = path.resolve(inputPath);
  if (!fs.statSync(root).isDirectory() || fs.lstatSync(root).isSymbolicLink()) throw new Error('Choose a regular local folder.');
  const canonical = fs.realpathSync(root);
  const existing = store.list('projects').find(p => p.path === canonical);
  return existing || store.put('projects', { name, path: canonical, access: 'read_only' });
}

const deniedName = name => /^(\.env($|\.)|\.git$|\.ssh$|node_modules$)|\.(pem|key|pfx|p12)$/i.test(name);
export function readProject(store, projectId, relative = '.', listing = false) {
  const project = store.get('projects', projectId);
  if (!project) throw new Error('Project is not registered.');
  if (typeof relative !== 'string' || relative.length > 1000 || relative.includes(':') || relative.split(/[\\/]/).some(deniedName)) throw new Error('This file path is not available to the agent.');
  const target = assertPlainTree(project.path, relative);
  if (listing) return fs.readdirSync(target, { withFileTypes: true }).filter(e => !e.isSymbolicLink() && !deniedName(e.name)).slice(0, 100).map(e => ({ name: e.name, directory: e.isDirectory() }));
  const stat = fs.statSync(target);
  if (!stat.isFile() || stat.size > 100000) throw new Error('Read a text file smaller than 100 KB.');
  const text = fs.readFileSync(target, 'utf8');
  if (text.includes('\0')) throw new Error('Binary files are not supported.');
  return { path: target, digest: hash(text), text: text.slice(0, 16000), truncated: text.length > 16000 };
}

export function proposalDigest(p) {
  return hash(JSON.stringify({ kind: p.kind, title: p.title, text: p.text, filename: p.filename || null }));
}
export function propose(store, { kind, title, text, filename }, runId) {
  if (!['memory', 'file'].includes(kind)) throw new Error('Unknown proposal kind.');
  title = bounded(title, 'Title', 160);
  bounded(text, 'Content', 30000);
  if (kind === 'file') validateFilename(filename);
  const proposal = { kind, title, text, filename: kind === 'file' ? filename : null, runId, status: 'pending' };
  proposal.digest = proposalDigest(proposal);
  return store.put('proposals', proposal);
}
function validateFilename(name) {
  if (typeof name !== 'string' || !/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}$/.test(name) || /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(name) || /[. ]$/.test(name)) throw new Error('Use a simple filename without folders or reserved names.');
}

export function approve(store, workbench, id, digest) {
  const p = store.get('proposals', id);
  if (!p || p.status !== 'pending') throw new Error('Proposal is not pending.');
  if (digest !== p.digest || proposalDigest(p) !== digest) throw new Error('Proposal content changed; review it again.');
  if (p.kind === 'file') {
    validateFilename(p.filename);
    fs.mkdirSync(workbench, { recursive: true });
    if (fs.lstatSync(workbench).isSymbolicLink()) throw new Error('Workbench must not be a linked folder.');
    if (fs.existsSync(path.join(workbench, p.filename))) throw new Error('That file already exists; choose a new filename.');
  }
  store.put('proposals', { ...p, status: 'applying' });
  try {
    let effect;
    if (p.kind === 'memory') {
      effect = store.put('memories', { id: `proposal-${id}`, title: p.title, text: p.text, sourceProposal: id, digest: hash(p.text), authority: 'user_reviewed_note' });
      if (store.get('memories', effect.id)?.text !== p.text) throw new Error('Memory readback failed.');
    } else {
      const target = path.join(workbench, p.filename);
      fs.writeFileSync(target, p.text, { flag: 'wx', encoding: 'utf8' });
      if (hash(fs.readFileSync(target)) !== hash(p.text)) throw new Error('File readback failed.');
      effect = { path: target, digest: hash(p.text) };
    }
    const result = store.put('proposals', { ...p, status: 'approved', approvedAt: new Date().toISOString(), effect });
    store.event('proposal_verified', { proposalId: id, effect });
    return result;
  } catch (error) {
    store.put('proposals', { ...p, status: 'uncertain', reason: error.message });
    throw error;
  }
}

export function newRun(store, sessionId, role) {
  return store.put('runs', { id: randomUUID(), sessionId, role, status: 'running', startedAt: new Date().toISOString() });
}
