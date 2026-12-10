import { createHash } from 'node:crypto';
import { buildContextPacket } from './context.mjs';

export const CONTEXT_POLICY = Object.freeze({
  version: 1,
  roles: Object.freeze(['coding', 'project', 'personal', 'research']),
  maxBytes: 12000,
  maxActive: 4,
  authority: 'reference_only',
  execution: false,
  automaticSpawning: false,
  permissionInheritance: false,
});

const digest = value => createHash('sha256').update(JSON.stringify(value), 'utf8').digest('hex');
const byteLength = value => Buffer.byteLength(JSON.stringify(value), 'utf8');
export const CONTEXT_POLICY_FINGERPRINT = digest(CONTEXT_POLICY);
const validRole = role => CONTEXT_POLICY.roles.includes(role);

function integrity(record) {
  if (record.managed !== true) return 'legacy_unsealed';
  try {
    const packet = record.packet;
    return packet && validRole(packet.role) && record.role === packet.role
      && record.task === packet.task && packet.contextOnly === true
      && packet.trainedCapability === false && record.bytes === byteLength(packet)
      && Number.isInteger(packet.budgetBytes) && packet.budgetBytes >= 2048
      && packet.budgetBytes <= CONTEXT_POLICY.maxBytes && record.bytes <= packet.budgetBytes
      && record.digest === digest(packet) && /^[0-9a-f]{64}$/.test(record.policyFingerprint)
      ? 'verified' : 'invalid';
  } catch { return 'invalid'; }
}

function latestForRole(records, role) {
  return records.filter(record => record.managed === true
    && (record.role === role || record.packet?.role === role)).at(-1);
}

export function getContextPacket(store, id) {
  if (typeof id !== 'string' || !id) throw new Error('Choose a saved context packet.');
  const record = store.get('contextPackets', id);
  if (!record) throw new Error('Context packet not found.');
  const checked = integrity(record);
  if (checked === 'invalid') throw new Error('Context packet integrity check failed. Rebuild from the source records.');
  return { ...record, integrity: checked };
}

function appendPacket(store, input, snapshot, parent = null) {
  const { role = 'project', task, maxBytes = 6000 } = input || {};
  const packet = buildContextPacket(store, { role, task, maxBytes }, snapshot);
  const previous = latestForRole(store.list('contextPackets'), packet.role);
  const record = store.put('contextPackets', {
    role: packet.role, task: packet.task, bytes: byteLength(packet), packet,
    digest: digest(packet), managed: true,
    previousPacketId: previous?.id || null,
    parentPacketId: parent?.id || null,
    parentPacketDigest: parent?.digest || null,
    policyVersion: CONTEXT_POLICY.version,
    policyFingerprint: CONTEXT_POLICY_FINGERPRINT,
  });
  return { ...record, integrity: 'verified' };
}

export function saveContextPacket(store, input, snapshot = {}) {
  return appendPacket(store, input, snapshot);
}

export function listContextCycles(store) {
  const records = store.list('contextPackets');
  const releases = new Map(store.list('contextReleases').map(record => [record.id, record]));
  const latest = new Map(CONTEXT_POLICY.roles.map(role => [role, latestForRole(records, role)?.id]));
  return records.map(record => {
    const checked = integrity(record);
    const released = releases.get(record.id);
    const active = checked === 'verified' && latest.get(record.role) === record.id && !released;
    return {
      id: record.id, role: record.role, task: record.task, bytes: record.bytes,
      createdAt: record.createdAt, state: active ? 'active' : 'archived',
      integrity: checked, digest: record.digest || null,
      previousPacketId: record.previousPacketId || null,
      parentPacketId: record.parentPacketId || null,
      policyFingerprint: record.policyFingerprint || null,
      releasedAt: released?.createdAt || null,
    };
  });
}

export function releaseContextPacket(store, id) {
  const record = getContextPacket(store, id);
  if (record.integrity !== 'verified') throw new Error('This older packet has no saved integrity seal. Build a new packet first.');
  const existing = store.get('contextReleases', id);
  const release = existing || store.put('contextReleases', {
    id, packetDigest: record.digest, action: 'release_working_context',
    authority: 'reference_only', retained: true,
  });
  return { id, state: 'archived', retained: true, releasedAt: release.createdAt };
}

export function recallContextPacket(store, id, options = {}, snapshot = {}) {
  const previous = getContextPacket(store, id);
  if (previous.integrity !== 'verified') throw new Error('This older packet has no saved integrity seal. Build a new packet first.');
  return appendPacket(store, {
    role: previous.packet.role,
    task: previous.packet.task,
    maxBytes: options?.maxBytes ?? previous.packet.budgetBytes,
  }, snapshot, previous);
}
