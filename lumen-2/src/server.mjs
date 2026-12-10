import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomBytes } from 'node:crypto';
import { Store } from './store.mjs';
import { EcologyAgent, VALID_MODES } from './ecology-agent.mjs';
import { approve, bounded, hash, registerProject, seed } from './kernel.mjs';
import { saveContextPacket, getContextPacket, listContextCycles, releaseContextPacket, recallContextPacket } from './context-cycle.mjs';
import { createBraidSnapshot, recoverBraidSnapshot, readBraidRecovery, braidState } from './braid.mjs';
import { buildMirrorArrayState } from './mirror-array.mjs';

function latestMirrorTelemetry(store) {
  const msgs = store.list('messages');
  for (let i = msgs.length - 1; i >= 0; i--) {
    const g = msgs[i].generation;
    if (['scale_5p2m_h8', 'scale_1p7m_h8', 'mirrorfield_cdma', 'mirror_ecology'].includes(g?.ecologyMode) && g.telemetry?.resonanceState) return { ...g.telemetry, messageId: msgs[i].id, createdAt: msgs[i].createdAt };
  }
  return null;
}

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
// Source-only distribution starts with no registered private documents.
const DEFAULT_SOURCES = [];

async function body(req) {
  let size = 0; const chunks = [];
  for await (const chunk of req) { size += chunk.length; if (size > 64000) throw new Error('Request is too large.'); chunks.push(chunk); }
  return JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}');
}

function readSmallJson(filename) {
  try {
    if (fs.statSync(filename).size > 512000) return null;
    return JSON.parse(fs.readFileSync(filename, 'utf8'));
  } catch { return null; }
}

export function createApp({ dataDir = path.join(ROOT, 'data'), sourcePaths = DEFAULT_SOURCES, onShutdown, shutdownWaitMs = 145000, agentOptions } = {}) {
  fs.mkdirSync(dataDir, { recursive: true });
  const store = new Store(path.join(dataDir, 'lumen2.sqlite'));
  seed(store, sourcePaths);
  const agent = new EcologyAgent(store, agentOptions);
  const csrf = randomBytes(32).toString('hex');
  const workbench = path.join(dataDir, 'workbench');
  const braidRoot = path.join(dataDir, 'braid');
  let closing = false, closePromise;
  const instanceId = randomBytes(16).toString('hex');

  const server = http.createServer(async (req, res) => {
    const port = server.address()?.port;
    const hosts = [`127.0.0.1:${port}`, `localhost:${port}`];
    const json = (status, data) => { res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' }); res.end(JSON.stringify(data)); };
    res.setHeader('Cache-Control', 'no-store');
    res.setHeader('X-Content-Type-Options', 'nosniff');
    res.setHeader('Referrer-Policy', 'no-referrer');
    res.setHeader('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'");
    if (!hosts.includes(req.headers.host) || (req.headers.origin && !hosts.map(h => `http://${h}`).includes(req.headers.origin))) return json(403, { error: 'Local origin required.' });
    if (!['GET', 'POST', 'PATCH'].includes(req.method)) return json(405, { error: 'Method not supported.' });
    if (req.method !== 'GET' && req.headers['x-lumen-token'] !== csrf) return json(403, { error: 'Refresh Lumen 2 before making changes.' });

    try {
      const url = new URL(req.url, `http://${req.headers.host}`);
      const route = url.pathname;
      if (req.method === 'GET' && route === '/api/instance') return json(200, {
        app: 'lumen-si-2', protocol: 2, instanceId, root: ROOT, pid: process.pid, shutdownSupported: true, closing,
      });
      if (closing && req.method !== 'GET' && route !== '/api/stop') return json(409, { error: 'Lumen 2 is saving and closing. Wait for the launcher to reopen it.' });
      if (req.method === 'GET' && route === '/favicon.ico') {
        const icoPath = path.join(ROOT, 'assets', 'lumen2.ico');
        if (fs.existsSync(icoPath)) {
          res.writeHead(200, { 'Content-Type': 'image/x-icon' });
          return res.end(fs.readFileSync(icoPath));
        }
      }
      if (req.method === 'GET' && ['/', '/index.html', '/app.js', '/style.css'].includes(route)) {
        const filename = route === '/' ? 'index.html' : route.slice(1);
        const content = fs.readFileSync(path.join(ROOT, 'public', filename));
        const type = filename.endsWith('.js') ? 'text/javascript' : filename.endsWith('.css') ? 'text/css' : 'text/html';
        res.writeHead(200, { 'Content-Type': `${type}; charset=utf-8` });
        return res.end(content);
      }
      if (req.method === 'GET' && route === '/api/state') return json(200, {
        csrf,
        self: store.get('config', 'self'),
        settings: store.get('config', 'settings'),
        chat: agent.status(),
        scaleBenchmark: readSmallJson(path.join(ROOT, 'research', 'checkpoints', 'scale-benchmark-summary.json')),
        h8WindtunnelBenchmark: readSmallJson(path.join(ROOT, 'research', 'checkpoints', 'h8-windtunnel-summary.json')),
        mirrorfieldBenchmark: readSmallJson(path.join(ROOT, 'research', 'checkpoints', 'mirrorfield-benchmark-summary.json')),
        ecologyBenchmark: readSmallJson(path.join(ROOT, 'research', 'checkpoints', 'benchmark-summary.json')),
        coherenceBenchmark: readSmallJson(path.join(ROOT, 'research', 'checkpoints', 'coherence-benchmark-summary.json')) || readSmallJson(path.join(ROOT, 'research', 'checkpoints', 'stage12-summary.json')),
        mirrorArray: (() => { const tel = latestMirrorTelemetry(store); return { ...buildMirrorArrayState(tel), sourceTurn: tel ? { messageId: tel.messageId, createdAt: tel.createdAt, resonanceCounts: tel.resonanceCounts || null } : null }; })(),
        braid: braidState(store),
        context: {
          available: Boolean(readSmallJson(path.join(dataDir, 'context', 'snapshot.json'))),
          cycles: listContextCycles(store).filter((item, index, all) => item.state === 'active' || index >= all.length - 8),
          handoffs: store.list('handoffs').slice(-8),
          packets: store.list('contextPackets').slice(-4).map(({ id, role, task, bytes, createdAt }) => ({ id, role, task, bytes, createdAt })),
        },
        sessions: store.list('sessions'),
        memories: store.list('memories'),
        tasks: store.list('tasks'),
        sources: store.list('sources').map(({ text, ...s }) => ({ ...s, excerpt: text.slice(0, 260) })),
        proposals: store.list('proposals'),
        events: store.list('events').slice(-80),
        projects: store.list('projects'),
        activeRun: agent.active ? { id: agent.active.id, sessionId: agent.active.sessionId, status: 'running' } : null,
      });
      if (req.method === 'GET' && route === '/api/mirror-array') {
        const st = url.searchParams.get('state');
        const am = url.searchParams.get('active');
        if (st || am) {
          if (st && !['calm', 'stressed', 'witness'].includes(st)) return json(400, { error: 'Unknown resonance state.' });
          const active = am === null || am === '' ? null : Number(am);
          if (active !== null && !(Number.isInteger(active) && active >= 0 && active <= 18)) return json(400, { error: 'Mirror IDs run 0–18.' });
          return json(200, buildMirrorArrayState({ resonanceState: st || 'witness', activeMirrorId: active }));
        }
        return json(200, buildMirrorArrayState(latestMirrorTelemetry(store)));
      }
      if (req.method === 'GET' && route === '/api/session') {
        const id = url.searchParams.get('id'); const session = store.get('sessions', id);
        if (!session) return json(404, { error: 'Conversation not found.' });
        return json(200, { session, messages: store.list('messages').filter(m => m.sessionId === id) });
      }
      if (req.method === 'GET' && route === '/api/context') return json(200, getContextPacket(store, url.searchParams.get('id')));
      const recoveryDownload = route.match(/^\/api\/braid\/recovery\/([a-zA-Z0-9-]+)$/);
      if (req.method === 'GET' && recoveryDownload) {
        const payload = readBraidRecovery(store, braidRoot, recoveryDownload[1]);
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Disposition': `attachment; filename="lumen2-recovered-${recoveryDownload[1]}.json"` });
        return res.end(payload);
      }
      if (req.method === 'GET') return json(404, { error: 'Not found.' });

      const input = await body(req);
      if (req.method === 'POST' && route === '/api/mode') {
        if (!VALID_MODES.includes(input.ecologyMode)) throw new Error('Unsupported ecology mode.');
        const settings = store.put('config', { ...store.get('config', 'settings'), ecologyMode: input.ecologyMode });
        store.event('ecology_mode_changed', { ecologyMode: input.ecologyMode });
        return json(200, settings);
      }
      if (req.method === 'POST' && route === '/api/braid/snapshot') return json(200, createBraidSnapshot(store, braidRoot));
      const braidRecover = route.match(/^\/api\/braid\/([a-zA-Z0-9-]+)\/recover$/);
      if (req.method === 'POST' && braidRecover) return json(200, recoverBraidSnapshot(store, braidRoot, braidRecover[1]));
      if (route === '/api/context' && req.method === 'POST') {
        const snapshot = readSmallJson(path.join(dataDir, 'context', 'snapshot.json')) || {};
        return json(200, saveContextPacket(store, input, snapshot));
      }
      const contextAction = route.match(/^\/api\/context\/([a-zA-Z0-9-]+)\/(release|recall)$/);
      if (contextAction && req.method === 'POST') {
        if (contextAction[2] === 'release') return json(200, releaseContextPacket(store, contextAction[1]));
        const snapshot = readSmallJson(path.join(dataDir, 'context', 'snapshot.json')) || {};
        return json(200, recallContextPacket(store, contextAction[1], input, snapshot));
      }
      if (route === '/api/handoff' && req.method === 'POST') {
        if (!['project', 'coding', 'personal', 'research'].includes(input.role)) throw new Error('Choose a supported role.');
        const task = bounded(input.task, 'Task', 700);
        const completed = bounded(input.completed, 'Completed work', 1500);
        const next = bounded(input.next, 'Next step', 1500);
        const openQuestions = typeof input.openQuestions === 'string' ? input.openQuestions.slice(0, 1500) : '';
        const previous = store.list('handoffs').filter(item => item.role === input.role).at(-1);
        const handoff = store.put('handoffs', { role: input.role, task, completed, next, openQuestions, parentId: previous?.id || null, authority: 'user_submitted_handoff', verified: false });
        return json(200, handoff);
      }
      if (route === '/api/shutdown' && req.method === 'POST') {
        closing = true;
        try {
          const deadline = Date.now() + shutdownWaitMs;
          while (agent.active) {
            if (Date.now() >= deadline) throw new Error('The current turn has not finished. Lumen 2 was left running; stop the turn or try again shortly.');
            await new Promise(resolve => setTimeout(resolve, 50));
          }
          store.event('workspace_saved_for_restart', { instanceId });
          store.checkpoint();
          res.once('finish', () => {
            close().then(() => onShutdown?.()).catch(error => console.error(`Lumen 2 could not close: ${error.message}`));
          });
          return json(200, { saved: true, closing: true, instanceId });
        } catch (error) { closing = false; throw error; }
      }
      if (route === '/api/chat') return json(200, await agent.chat(input));
      if (route === '/api/stop') return json(200, agent.stop());
      if (route === '/api/memory') {
        const title = bounded(input.title, 'Title', 160), text = bounded(input.text, 'Memory', 12000);
        const memory = store.put('memories', { title, text, digest: hash(text), authority: 'user_written_note' });
        store.event('memory_saved', { memoryId: memory.id }); return json(200, memory);
      }
      if (route === '/api/tasks') return json(200, store.put('tasks', { title: bounded(input.title, 'Task', 300), status: 'open' }));
      const task = route.match(/^\/api\/tasks\/([a-zA-Z0-9-]+)$/);
      if (task && req.method === 'PATCH') {
        const existing = store.get('tasks', task[1]);
        if (!existing || !['open', 'done'].includes(input.status)) throw new Error('Task or status is invalid.');
        return json(200, store.put('tasks', { ...existing, status: input.status }));
      }
      if (route === '/api/projects') return json(200, registerProject(store, input.name, input.path));
      const proposal = route.match(/^\/api\/proposals\/([a-zA-Z0-9-]+)\/(approve|reject)$/);
      if (proposal) {
        if (proposal[2] === 'approve') return json(200, approve(store, workbench, proposal[1], input.digest));
        const p = store.get('proposals', proposal[1]);
        if (!p || p.status !== 'pending') throw new Error('Proposal is not pending.');
        store.event('proposal_rejected', { proposalId: p.id });
        return json(200, store.put('proposals', { ...p, status: 'rejected' }));
      }
      return json(404, { error: 'Not found.' });
    } catch (error) { return json(400, { error: error.message, ...(error.sessionId ? { sessionId: error.sessionId } : {}) }); }
  });

  server.requestTimeout = 150000;
  function close() {
    if (!closePromise) {
      closing = true;
      agent.stop();
      closePromise = (async () => {
        while (agent.active) await new Promise(resolve => setTimeout(resolve, 50));
        await new Promise(resolve => { server.close(resolve); server.closeIdleConnections(); });
        store.checkpoint();
        store.close();
      })();
    }
    return closePromise;
  }
  return { server, store, agent, close };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.LUMEN2_PORT || 3220);
  const dataDir = path.join(ROOT, 'data');
  fs.mkdirSync(dataDir, { recursive: true });
  const lockPath = path.join(dataDir, 'server.lock');
  if (fs.existsSync(lockPath)) {
    const pid = Number(fs.readFileSync(lockPath, 'utf8'));
    let alive = true;
    try { if (!Number.isInteger(pid) || pid <= 0) throw new Error('Invalid lock.'); process.kill(pid, 0); }
    catch (error) { if (error.code === 'ESRCH') alive = false; }
    if (alive) { console.error('Lumen 2 already has a running process or an uncertain lock. Open its existing window; do not start a second copy.'); process.exit(1); }
    fs.unlinkSync(lockPath);
  }
  fs.writeFileSync(lockPath, String(process.pid), { flag: 'wx' });
  process.on('exit', () => {
    try { if (fs.readFileSync(lockPath, 'utf8') === String(process.pid)) fs.unlinkSync(lockPath); } catch {}
  });
  const app = createApp({ onShutdown: () => process.exit(0) });
  app.server.on('error', error => { console.error(`Lumen 2 could not start: ${error.message}`); app.store.close(); process.exitCode = 1; });
  app.server.listen(port, '127.0.0.1', () => console.log(`Lumen 2 is local at http://127.0.0.1:${port}\nPress Ctrl+C to stop. No cloud model connection.`));
  process.on('SIGINT', async () => { await app.close(); process.exit(0); });
  process.on('SIGTERM', async () => { await app.close(); process.exit(0); });
}
