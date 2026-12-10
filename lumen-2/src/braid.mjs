import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { encodeFragments, decodeFragments, MAX_BRAID_PAYLOAD_BYTES } from './braid-codec.mjs';

const ALGORITHM = 'lumen-gf256-polynomial-3-of-5-v1';
const FORMAT = 'lumen-braid-v1';
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const serialize = value => Buffer.from(JSON.stringify(value, null, 2) + '\n');
const uuid = value => typeof value === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value);
const digest = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);

function checkId(id) {
  if (!uuid(id)) throw new Error('Choose a valid Braid snapshot.');
  return id;
}

function archivePath(root, ...parts) {
  const base = path.resolve(root);
  const target = path.resolve(base, ...parts);
  const relative = path.relative(base, target);
  if (relative === '..' || relative.startsWith(`..${path.sep}`) || path.isAbsolute(relative)) throw new Error('Invalid archive path.');
  let current = path.parse(target).root;
  for (const part of target.slice(current.length).split(path.sep).filter(Boolean)) {
    current = path.join(current, part);
    try { if (fs.lstatSync(current).isSymbolicLink()) throw new Error('Linked archive paths are not supported.'); }
    catch (error) { if (error.code !== 'ENOENT') throw error; }
  }
  return target;
}

function writeNew(root, parts, bytes) {
  const filename = archivePath(root, ...parts);
  fs.mkdirSync(path.dirname(filename), { recursive: true });
  const fd = fs.openSync(filename, 'wx');
  try { fs.writeFileSync(fd, bytes); fs.fsyncSync(fd); }
  finally { fs.closeSync(fd); }
  return filename;
}

function readBounded(root, parts, maxBytes) {
  const filename = archivePath(root, ...parts);
  const fd = fs.openSync(filename, 'r');
  try {
    const info = fs.fstatSync(fd);
    if (!info.isFile() || info.size > maxBytes) throw new Error('Archive file is not a bounded regular file.');
    const bytes = Buffer.alloc(info.size);
    let offset = 0;
    while (offset < bytes.length) {
      const read = fs.readSync(fd, bytes, offset, bytes.length - offset, offset);
      if (!read) throw new Error('Archive file changed while reading.');
      offset += read;
    }
    if (fs.fstatSync(fd).size !== info.size) throw new Error('Archive file changed while reading.');
    return bytes;
  } finally { fs.closeSync(fd); }
}

function ledgerCount(bytes) {
  const decoded = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  const value = JSON.parse(decoded);
  if (value?.format !== 'lumen-records-v1' || !Array.isArray(value.records)) throw new Error('Unsupported recovered record format.');
  const seen = new Set();
  let previousOrdinal = 0;
  for (const row of value.records) {
    if (!row || !Number.isSafeInteger(row.ordinal) || row.ordinal <= previousOrdinal
      || typeof row.kind !== 'string' || !row.kind || typeof row.id !== 'string' || !row.id || typeof row.payload !== 'string'
      || ['braidSnapshots', 'braidRecoveries'].includes(row.kind)) throw new Error('Invalid recovered record.');
    previousOrdinal = row.ordinal;
    const key = JSON.stringify([row.kind, row.id]);
    if (seen.has(key)) throw new Error('Duplicate recovered record.');
    seen.add(key);
    const record = JSON.parse(row.payload);
    if (!record || Array.isArray(record) || typeof record !== 'object' || record.id !== row.id) throw new Error('Invalid recovered record identity.');
  }
  return value.records.length;
}

function loadManifest(root, id, expectedDigest) {
  checkId(id);
  if (!digest(expectedDigest)) throw new Error('A trusted manifest fingerprint is required.');
  const locations = [['snapshots', id, 'manifest.json'],
    ...Array.from({ length: 5 }, (_, index) => ['nodes', `node-${index + 1}`, `${id}.manifest.json`])];
  let bytes;
  for (const location of locations) {
    try {
      const candidate = readBounded(root, location, 16000);
      if (sha(candidate) === expectedDigest) { bytes = candidate; break; }
    } catch {}
  }
  if (!bytes) throw new Error('No snapshot manifest matches its trusted fingerprint.');
  const value = JSON.parse(bytes.toString('utf8'));
  if (value?.format !== FORMAT || value.algorithm !== ALGORITHM || value.id !== id || value.threshold !== 3 || value.total !== 5
    || !Number.isSafeInteger(value.bytes) || value.bytes < 1 || value.bytes > MAX_BRAID_PAYLOAD_BYTES
    || !Number.isSafeInteger(value.recordCount) || value.recordCount < 0 || !digest(value.digest)
    || !Array.isArray(value.fragments) || value.fragments.length !== 5) throw new Error('Unsupported or invalid snapshot manifest.');
  for (let index = 0; index < 5; index++) {
    const part = value.fragments[index];
    if (part?.index !== index || part.bytes !== Math.ceil(value.bytes / 3) || !digest(part.digest)) throw new Error('Invalid snapshot fragment manifest.');
  }
  return { manifest: value, manifestBytes: bytes };
}

export function createBraidSnapshot(store, root) {
  const payload = store.exportRecords(MAX_BRAID_PAYLOAD_BYTES);
  const recordCount = ledgerCount(payload);
  const id = randomUUID(), createdAt = new Date().toISOString();
  const fragments = encodeFragments(payload);
  const manifest = { format: FORMAT, algorithm: ALGORITHM, id, createdAt, threshold: 3, total: 5,
    bytes: payload.length, digest: sha(payload), recordCount, scope: 'local_record_ledger',
    fragments: fragments.map((bytes, index) => ({ index, bytes: bytes.length, digest: sha(bytes) })) };
  for (let index = 0; index < fragments.length; index++) writeNew(root, ['nodes', `node-${index + 1}`, `${id}.part`], fragments[index]);
  const manifestBytes = serialize(manifest);
  for (let index = 0; index < 5; index++) writeNew(root, ['nodes', `node-${index + 1}`, `${id}.manifest.json`], manifestBytes);
  writeNew(root, ['snapshots', id, 'manifest.json'], manifestBytes);
  const receipt = { id, createdAt, bytes: payload.length, recordCount, digest: manifest.digest,
    manifestDigest: sha(manifestBytes), threshold: 3, fragments: 5, scope: 'local_record_ledger' };
  writeNew(root, ['receipts', `${id}.json`], serialize(receipt));
  return store.put('braidSnapshots', receipt);
}

export function reconstructBraid(root, id, manifestDigest) {
  const { manifest, manifestBytes } = loadManifest(root, id, manifestDigest);
  const verified = [], unavailableFragments = [];
  for (const part of manifest.fragments) {
    try {
      const bytes = readBounded(root, ['nodes', `node-${part.index + 1}`, `${id}.part`], part.bytes);
      if (bytes.length !== part.bytes || sha(bytes) !== part.digest) throw new Error('Fragment content failed verification.');
      verified.push({ index: part.index, bytes });
    } catch (error) {
      unavailableFragments.push({ index: part.index, reason: error.code === 'ENOENT' ? 'missing' : 'failed_verification' });
    }
  }
  if (verified.length < 3) throw new Error(`Recovery requires 3 verified fragments; ${verified.length} remain. No reconstruction was saved.`);
  const payload = decodeFragments(verified, manifest.bytes);
  if (sha(payload) !== manifest.digest) throw new Error('Recovered content does not match the original fingerprint.');
  if (ledgerCount(payload) !== manifest.recordCount) throw new Error('Recovered record count does not match the manifest.');
  return { payload, manifest, manifestBytes, manifestDigest,
    verifiedFragments: verified.map(part => part.index), usedFragments: verified.slice(0, 3).map(part => part.index), unavailableFragments };
}

export function stageBraidRecovery(root, snapshotId, manifestDigest) {
  const recovered = reconstructBraid(root, snapshotId, manifestDigest);
  const id = randomUUID();
  const prefix = ['recoveries', id];
  writeNew(root, [...prefix, 'records.json'], recovered.payload);
  const repaired = encodeFragments(recovered.payload);
  for (let index = 0; index < 5; index++) {
    if (sha(repaired[index]) !== recovered.manifest.fragments[index].digest) throw new Error('Regenerated fragment failed verification.');
    writeNew(root, [...prefix, 'nodes', `node-${index + 1}`, `${snapshotId}.part`], repaired[index]);
    writeNew(root, [...prefix, 'nodes', `node-${index + 1}`, `${snapshotId}.manifest.json`], recovered.manifestBytes);
  }
  writeNew(root, [...prefix, 'snapshots', snapshotId, 'manifest.json'], recovered.manifestBytes);
  const report = { id, snapshotId, createdAt: new Date().toISOString(), status: 'verified_staged', authority: 'reference_only',
    digest: recovered.manifest.digest, manifestDigest, bytes: recovered.payload.length, recordCount: recovered.manifest.recordCount,
    verifiedFragments: recovered.verifiedFragments, usedFragments: recovered.usedFragments, unavailableFragments: recovered.unavailableFragments };
  writeNew(root, [...prefix, 'receipt.json'], serialize(report));
  return report;
}

export function recoverBraidSnapshot(store, root, id) {
  checkId(id);
  const receipt = store.get('braidSnapshots', id);
  if (!receipt) throw new Error('Snapshot receipt not found. Offline recovery requires the retained manifest fingerprint.');
  const recovered = stageBraidRecovery(root, id, receipt.manifestDigest);
  return store.put('braidRecoveries', recovered);
}

export function readBraidRecovery(store, root, id) {
  checkId(id);
  const receipt = store.get('braidRecoveries', id);
  if (!receipt || receipt.status !== 'verified_staged' || !digest(receipt.digest)) throw new Error('Verified recovery not found.');
  const payload = readBounded(root, ['recoveries', id, 'records.json'], MAX_BRAID_PAYLOAD_BYTES);
  if (sha(payload) !== receipt.digest || payload.length !== receipt.bytes) throw new Error('Saved recovery failed verification. Recover it again from its fragments.');
  ledgerCount(payload);
  return payload;
}

export function braidState(store) {
  return { threshold: 3, fragments: 5, scope: 'local_record_ledger',
    snapshots: store.list('braidSnapshots').slice(-8), recoveries: store.list('braidRecoveries').slice(-8) };
}
