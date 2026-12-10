import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawn } from 'node:child_process';
import { randomBytes, createHash } from 'node:crypto';
import { bounded, newRun } from './kernel.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SCRIPT = path.join(ROOT, 'research', 'infer_lumen2.py');
const DEFAULT_MANIFEST = path.join(ROOT, 'research', 'checkpoints', 'manifest.json');
const PYTHON = process.env.LUMEN2_PYTHON || path.join(ROOT, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');

export const NATIVE_CONTEXT_BYTES = 3072;
export const NATIVE_OUTPUT_BYTES = 260;
export const VALID_MODES = ['scale_5p2m_h8', 'scale_1p7m_h8', 'mirrorfield_cdma', 'mirror_ecology', 'ecology', 'student', 'backbone_only', 'relational_only', 'dialogue_only'];
export const VALID_ALIGNMENTS = ['aligned', 'swapped_codes', 'swapped_roles', 'swapped_clauses', 'unaligned_perm'];

const digest = value => createHash('sha256').update(value).digest('hex');
const cleanText = raw => raw.toString('utf8').replace(/[\p{Cc}\p{Cf}\p{Cs}]/gu, c => c === '\n' || c === '\t' ? c : '');
const regularFile = filename => { try { return fs.statSync(filename).isFile(); } catch { return false; } };

export function ecologyContext(history, message) {
  let context = `User: ${message}\nLumen:`;
  if (Buffer.byteLength(context) > NATIVE_CONTEXT_BYTES) {
    throw new Error('Keep this message under about 3 KB. Your current message is never silently shortened.');
  }
  let included = 0;
  for (const item of history.slice(-4).reverse()) {
    if (!['user', 'assistant'].includes(item.role)) continue;
    const prefix = `${item.role === 'user' ? 'User' : 'Lumen'}: ${item.content}\n`;
    if (Buffer.byteLength(prefix + context) > NATIVE_CONTEXT_BYTES) break;
    context = prefix + context;
    included++;
  }
  return { context, historyMessages: included };
}

export function runEcologyPython(payload, { signal, pythonPath = PYTHON, manifestPath = DEFAULT_MANIFEST }) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(signal.reason);
    const child = spawn(pythonPath, [SCRIPT, '--manifest', manifestPath], {
      cwd: ROOT, windowsHide: true, shell: false, stdio: ['pipe', 'pipe', 'pipe'],
      env: { ...process.env, PYTHONIOENCODING: 'utf-8', OPENBLAS_NUM_THREADS: '1', OMP_NUM_THREADS: '1' },
    });
    const chunks = [];
    let size = 0, failure = null;
    const abort = () => { failure ||= signal.reason || new Error('Stopped.'); child.kill(); };
    signal.addEventListener('abort', abort, { once: true });
    child.stdout.on('data', chunk => {
      size += chunk.length;
      if (size > 65536) { failure ||= new Error('Local inference returned too much data.'); child.kill(); }
      else chunks.push(chunk);
    });
    child.stderr.resume();
    child.on('error', () => { failure ||= new Error('The local Python runner could not start.'); });
    child.stdin.on('error', () => { failure ||= new Error('The local inference request could not be delivered.'); });
    child.on('close', code => {
      signal.removeEventListener('abort', abort);
      if (failure) return reject(failure);
      if (code !== 0) return reject(new Error('Local Lumen 2 inference failed. Check the saved manifest and Python runtime.'));
      try { resolve(JSON.parse(Buffer.concat(chunks).toString('utf8'))); }
      catch { reject(new Error('Local Lumen 2 inference returned an invalid JSON payload.')); }
    });
    child.stdin.end(JSON.stringify(payload));
    if (signal.aborted) abort();
  });
}

export class EcologyAgent {
  constructor(store, { runner = runEcologyPython, pythonPath = PYTHON, manifestPath = DEFAULT_MANIFEST, timeoutMs = 35000 } = {}) {
    this.store = store;
    this.runner = runner;
    this.pythonPath = pythonPath;
    this.manifestPath = manifestPath;
    this.timeoutMs = timeoutMs;
    this.active = null;
  }

  readManifest() {
    if (!regularFile(this.manifestPath)) return null;
    try { return JSON.parse(fs.readFileSync(this.manifestPath, 'utf8')); }
    catch { return null; }
  }

  status() {
    const manifest = this.readManifest();
    let reason = !regularFile(this.pythonPath) ? 'Local zero-PyTorch Python is unavailable.'
      : !regularFile(SCRIPT) ? 'The Lumen 2 inference runner is unavailable.'
      : !manifest ? 'The Stage 11 checkpoint manifest is not yet installed.' : null;
    let ecoSha = null, stuSha = null, mirrorSha = null, mfSha = null, s5Sha = null, s1Sha = null;
    let ledger = null, mirrorLedger = null, mfLedger = null, s5Ledger = null, s1Ledger = null;
    let mirrorReason = null, mfReason = null, s5Reason = null, s1Reason = null;
    if (!reason) {
      try {
        const ecoPath = path.resolve(path.dirname(this.manifestPath), manifest.ecology.filename);
        const stuPath = path.resolve(path.dirname(this.manifestPath), manifest.student.filename);
        if (!regularFile(ecoPath) || !regularFile(stuPath)) {
          reason = 'One or more Stage 11 checkpoint files are missing.';
        } else {
          ecoSha = digest(fs.readFileSync(ecoPath));
          stuSha = digest(fs.readFileSync(stuPath));
          if (ecoSha !== manifest.ecology.sha256 || stuSha !== manifest.student.sha256) {
            reason = 'Saved checkpoint SHA-256 does not match the verified Stage 11 manifest.';
          }
          ledger = manifest.ecology.ledger || null;
        }
      } catch {
        reason = 'The Stage 11 checkpoints could not be verified.';
      }
      if (manifest?.mirrorEcology) {
        try {
          const mPath = path.resolve(path.dirname(this.manifestPath), manifest.mirrorEcology.filename);
          if (!regularFile(mPath)) mirrorReason = 'The Stage 12 Mirror Array checkpoint file is missing.';
          else {
            mirrorSha = digest(fs.readFileSync(mPath));
            if (mirrorSha !== manifest.mirrorEcology.sha256) { mirrorReason = 'Stage 12 checkpoint SHA-256 does not match the manifest.'; mirrorSha = null; }
            mirrorLedger = manifest.mirrorEcology.ledger || null;
          }
        } catch { mirrorReason = 'The Stage 12 checkpoint could not be verified.'; }
      } else {
        mirrorReason = 'The Stage 12 Mirror Array checkpoint is not installed yet.';
      }
      if (manifest?.mirrorfieldCdma) {
        try {
          const mfPath = path.resolve(path.dirname(this.manifestPath), manifest.mirrorfieldCdma.filename);
          if (!regularFile(mfPath)) mfReason = 'The Stage 14 Mirrorfield CDMA checkpoint file is missing.';
          else {
            mfSha = digest(fs.readFileSync(mfPath));
            if (mfSha !== manifest.mirrorfieldCdma.sha256) { mfReason = 'Stage 14 checkpoint SHA-256 does not match the manifest.'; mfSha = null; }
            mfLedger = manifest.mirrorfieldCdma.ledger || null;
          }
        } catch { mfReason = 'The Stage 14 Mirrorfield checkpoint could not be verified.'; }
      } else {
        mfReason = 'The Stage 14 Mirrorfield CDMA checkpoint is still training or not yet installed.';
      }
      if (manifest?.scale5p2m) {
        try {
          const s5Path = path.resolve(path.dirname(this.manifestPath), manifest.scale5p2m.filename);
          if (!regularFile(s5Path)) s5Reason = 'The Stage 15 4.8M Scaled H_8 checkpoint file is missing.';
          else {
            s5Sha = digest(fs.readFileSync(s5Path));
            if (s5Sha !== manifest.scale5p2m.sha256) { s5Reason = 'Stage 15 4.8M checkpoint SHA-256 does not match the manifest.'; s5Sha = null; }
            s5Ledger = manifest.scale5p2m.ledger || null;
          }
        } catch { s5Reason = 'The Stage 15 4.8M checkpoint could not be verified.'; }
      } else {
        s5Reason = 'The Stage 15 4.8M Scaled Epistemic H_8 checkpoint is not installed yet.';
      }
      if (manifest?.scale1p7m) {
        try {
          const s1Path = path.resolve(path.dirname(this.manifestPath), manifest.scale1p7m.filename);
          if (!regularFile(s1Path)) s1Reason = 'The Stage 15 1.7M Scaled H_8 checkpoint file is missing.';
          else {
            s1Sha = digest(fs.readFileSync(s1Path));
            if (s1Sha !== manifest.scale1p7m.sha256) { s1Reason = 'Stage 15 1.7M checkpoint SHA-256 does not match the manifest.'; s1Sha = null; }
            s1Ledger = manifest.scale1p7m.ledger || null;
          }
        } catch { s1Reason = 'The Stage 15 1.7M checkpoint could not be verified.'; }
      } else {
        s1Reason = 'The Stage 15 1.7M Scaled Epistemic H_8 checkpoint is not installed yet.';
      }
    }
    return {
      available: !reason,
      engine: 'lumen2-ecology',
      experimental: true,
      ecologySha256: ecoSha,
      studentSha256: stuSha,
      mirrorSha256: mirrorSha,
      mirrorfieldSha256: mfSha,
      scale5p2mSha256: s5Sha,
      scale1p7mSha256: s1Sha,
      mirrorAvailable: !reason && !mirrorReason,
      mirrorfieldAvailable: !reason && !mfReason,
      scale5p2mAvailable: !reason && !s5Reason,
      scale1p7mAvailable: !reason && !s1Reason,
      ...(mirrorReason ? { mirrorReason } : {}),
      ...(mfReason ? { mirrorfieldReason: mfReason } : {}),
      ...(s5Reason ? { scale5p2mReason: s5Reason } : {}),
      ...(s1Reason ? { scale1p7mReason: s1Reason } : {}),
      ledger,
      mirrorLedger,
      mirrorfieldLedger: mfLedger,
      scale5p2mLedger: s5Ledger,
      scale1p7mLedger: s1Ledger,
      label: s5Sha ? 'Lumen 2 · Stage 15 4.8M Verified Epistemic + H_8 CDMA Ecology'
        : mfSha ? 'Lumen 2 · Stage 14 Mirrorfield CDMA Ecology'
        : mirrorSha ? 'Lumen 2 · Stage 13 Coherence & Mirror Array Ecology'
        : 'Lumen 2 · Stage 11 Cognitive Ecology',
      maxInputBytes: NATIVE_CONTEXT_BYTES,
      maxOutputBytes: NATIVE_OUTPUT_BYTES,
      ...(reason ? { reason } : {}),
    };
  }

  stop() {
    if (this.active) this.active.controller.abort();
    return { stopped: Boolean(this.active) };
  }

  async chat({ sessionId, message, role = 'project', ecologyMode, hopfieldSteps, akornSteps, alignmentMode }) {
    if (this.active) throw new Error('Lumen 2 already has an active turn. Wait or press Stop.');
    message = bounded(message, 'Message', 10000);
    if (!['project', 'coding', 'personal', 'research'].includes(role)) throw new Error('Choose a supported role.');
    const mode = ecologyMode || this.store.get('config', 'settings')?.ecologyMode || 'ecology';
    if (!VALID_MODES.includes(mode)) throw new Error('Choose a valid ecology mode.');
    const hSteps = hopfieldSteps === undefined || hopfieldSteps === null || hopfieldSteps === '' ? null : Number(hopfieldSteps);
    const aSteps = akornSteps === undefined || akornSteps === null || akornSteps === '' ? null : Number(akornSteps);
    const align = alignmentMode || 'aligned';
    if (hSteps !== null && (!Number.isInteger(hSteps) || hSteps < 0 || hSteps > 8)) throw new Error('Hopfield settling steps must be 0–8.');
    if (aSteps !== null && (!Number.isInteger(aSteps) || aSteps < 1 || aSteps > 8)) throw new Error('Kuramoto AKOrN steps must be 1–8.');
    if (!VALID_ALIGNMENTS.includes(align)) throw new Error('Choose a supported CDMA reference alignment mode.');

    ecologyContext([], message);
    const session = sessionId ? this.store.get('sessions', sessionId) : this.store.put('sessions', { title: message.slice(0, 65), role });
    if (!session) throw new Error('Conversation not found.');
    const history = this.store.list('messages').filter(item => item.sessionId === session.id);
    const { context, historyMessages } = ecologyContext(history, message);
    const run = newRun(this.store, session.id, session.role || role);
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(this.timeoutMs)]);
    this.active = { id: run.id, sessionId: session.id, controller };
    this.store.put('messages', { sessionId: session.id, role: 'user', content: message, runId: run.id });
    this.store.event('run_started', { runId: run.id, sessionId: session.id, ecologyMode: mode, experimental: true });

    try {
      const status = this.status();
      if (!status.available) throw new Error(status.reason);
      if (mode === 'mirror_ecology' && !status.mirrorAvailable) throw new Error(status.mirrorReason || 'Stage 13 checkpoint unavailable.');
      if (mode === 'mirrorfield_cdma' && !status.mirrorfieldAvailable) throw new Error(status.mirrorfieldReason || 'Stage 14 Mirrorfield checkpoint unavailable.');
      if (mode === 'scale_5p2m_h8' && !status.scale5p2mAvailable) throw new Error(status.scale5p2mReason || 'Stage 15 4.8M checkpoint unavailable.');
      if (mode === 'scale_1p7m_h8' && !status.scale1p7mAvailable) throw new Error(status.scale1p7mReason || 'Stage 15 1.7M checkpoint unavailable.');
      const expectedSha = mode === 'student' ? status.studentSha256
        : mode === 'scale_5p2m_h8' ? status.scale5p2mSha256
        : mode === 'scale_1p7m_h8' ? status.scale1p7mSha256
        : mode === 'mirrorfield_cdma' ? status.mirrorfieldSha256
        : mode === 'mirror_ecology' ? status.mirrorSha256
        : status.ecologySha256;
      const temp = mode === 'backbone_only' ? 0.55 : 0.22;
      const payload = {
        context,
        count: NATIVE_OUTPUT_BYTES,
        seed: randomBytes(4).readUInt32LE(),
        temperature: temp,
        mode,
        ...(['mirror_ecology', 'mirrorfield_cdma', 'scale_5p2m_h8', 'scale_1p7m_h8'].includes(mode) && hSteps !== null ? { hopfieldSteps: hSteps } : {}),
        ...(mode === 'mirror_ecology' && aSteps !== null ? { akornSteps: aSteps } : {}),
        ...(['mirrorfield_cdma', 'scale_5p2m_h8', 'scale_1p7m_h8'].includes(mode) ? { alignmentMode: align } : {}),
      };
      const result = await this.runner(payload, { signal, pythonPath: this.pythonPath, manifestPath: this.manifestPath });
      signal.throwIfAborted();

      const raw = typeof result?.rawBase64 === 'string' ? Buffer.from(result.rawBase64, 'base64') : Buffer.alloc(0);
      if (result?.engine !== 'lumen2-ecology' || result.ecologyMode !== mode || result.experimental !== true
        || raw.toString('base64') !== result.rawBase64 || result.outputBytes !== raw.length || raw.length > NATIVE_OUTPUT_BYTES
        || result.inputBytes !== Buffer.byteLength(context) || result.inputSha256 !== digest(context)
        || result.checkpointSha256 !== expectedSha || result.seed !== payload.seed) {
        throw new Error('Local Lumen 2 inference returned inconsistent provenance.');
      }

      const content = cleanText(raw);
      const generation = {
        engine: 'lumen2-ecology',
        ecologyMode: mode,
        experimental: true,
        checkpointSha256: result.checkpointSha256,
        step: result.step,
        seed: payload.seed,
        temperature: payload.temperature,
        inputBytes: result.inputBytes,
        inputSha256: result.inputSha256,
        outputBytes: raw.length,
        rawBase64: result.rawBase64,
        historyMessages,
        context,
        telemetry: result.telemetry || {},
      };
      const assistant = this.store.put('messages', { sessionId: session.id, role: 'assistant', content, sources: [], runId: run.id, generation });
      this.store.put('runs', { ...run, status: 'completed', toolsUsed: 0, completedAt: new Date().toISOString(), engine: 'lumen2-ecology', ecologyMode: mode });
      this.store.event('run_completed', { runId: run.id, ecologyMode: mode, checkpointSha256: result.checkpointSha256, telemetry: result.telemetry });
      return { sessionId: session.id, runId: run.id, message: assistant, sources: [], proposals: [] };
    } catch (error) {
      const reason = controller.signal.aborted ? 'Stopped by user.' : signal.aborted ? 'Local model time limit reached.' : error.message;
      this.store.put('runs', { ...run, status: controller.signal.aborted ? 'cancelled' : 'failed', reason, engine: 'lumen2-ecology' });
      this.store.event('run_stopped', { runId: run.id, reason });
      const wrapped = new Error(reason);
      wrapped.sessionId = session.id;
      throw wrapped;
    } finally {
      this.active = null;
    }
  }
}
