import { randomUUID } from 'node:crypto';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { DatabaseSync } from 'node:sqlite';

function nonemptyString(value, label) {
  if (typeof value !== 'string' || value.trim().length === 0) {
    throw new TypeError(`${label} must be a nonempty string.`);
  }
  return value;
}

function recordObject(value, label) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    throw new TypeError(`${label} must be an object.`);
  }
  return value;
}

/** A local JSON record ledger backed by SQLite; no model or network access. */
export class Store {
  #db;
  #statements;
  #closed = false;

  constructor(dbPath) {
    nonemptyString(dbPath, 'dbPath');
    const location = dbPath === ':memory:' ? dbPath : resolve(dbPath);
    if (location !== ':memory:') mkdirSync(dirname(location), { recursive: true });

    this.#db = new DatabaseSync(location);
    try {
      this.#db.exec(`
        PRAGMA busy_timeout = 5000;
        PRAGMA journal_mode = WAL;
        CREATE TABLE IF NOT EXISTS records (
          kind TEXT NOT NULL,
          id TEXT NOT NULL,
          payload TEXT NOT NULL CHECK (json_valid(payload)),
          PRIMARY KEY (kind, id)
        );
      `);
      this.#statements = {
        list: this.#db.prepare(`
          SELECT payload FROM records WHERE kind = ?
          ORDER BY json_extract(payload, '$.createdAt') ASC, rowid ASC
        `),
        get: this.#db.prepare('SELECT payload FROM records WHERE kind = ? AND id = ?'),
        put: this.#db.prepare(`
          INSERT INTO records (kind, id, payload) VALUES (?, ?, ?)
          ON CONFLICT (kind, id) DO UPDATE SET payload = json_set(
            excluded.payload,
            '$.createdAt', json_extract(records.payload, '$.createdAt')
          )
          RETURNING payload
        `),
        remove: this.#db.prepare('DELETE FROM records WHERE kind = ? AND id = ?'),
      };
    } catch (error) {
      this.#db.close();
      throw error;
    }
  }

  #ready() {
    if (this.#closed) throw new Error('Store is closed.');
  }

  list(kind) {
    this.#ready();
    nonemptyString(kind, 'kind');
    return this.#statements.list.all(kind).map(row => JSON.parse(row.payload));
  }

  get(kind, id) {
    this.#ready();
    nonemptyString(kind, 'kind');
    nonemptyString(id, 'id');
    const row = this.#statements.get.get(kind, id);
    return row ? JSON.parse(row.payload) : null;
  }

  put(kind, record) {
    this.#ready();
    nonemptyString(kind, 'kind');
    recordObject(record, 'record');
    const id = nonemptyString(record.id ?? randomUUID(), 'record.id');
    const now = new Date().toISOString();
    const createdAt = record.createdAt ?? now;
    if (typeof createdAt !== 'string' || !Number.isFinite(Date.parse(createdAt))) {
      throw new TypeError('record.createdAt must be a valid date string.');
    }
    const payload = JSON.stringify({ ...record, id, createdAt, updatedAt: now });
    return JSON.parse(this.#statements.put.get(kind, id, payload).payload);
  }

  remove(kind, id) {
    this.#ready();
    nonemptyString(kind, 'kind');
    nonemptyString(id, 'id');
    return this.#statements.remove.run(kind, id).changes > 0;
  }

  event(type, data = {}) {
    nonemptyString(type, 'type');
    recordObject(data, 'data');
    return this.put('events', { type, ...data });
  }

  checkpoint() {
    this.#ready();
    const result = this.#db.prepare('PRAGMA wal_checkpoint(FULL)').get();
    if (result.busy) throw new Error('Memory is busy; Lumen 2 was left running. Try again after the current operation.');
    return result;
  }

  exportRecords(maxBytes = 8 * 1024 * 1024) {
    this.#ready();
    if (!Number.isSafeInteger(maxBytes) || maxBytes < 1 || maxBytes > 8 * 1024 * 1024) {
      throw new Error('Snapshot limit must be between 1 byte and 8 MiB.');
    }
    const where = "kind NOT IN ('braidSnapshots', 'braidRecoveries')";
    this.#db.exec('BEGIN');
    try {
      const { bytes } = this.#db.prepare(`SELECT coalesce(sum(length(cast(payload AS BLOB)) + length(cast(kind AS BLOB)) + length(cast(id AS BLOB))), 0) AS bytes FROM records WHERE ${where}`).get();
      if (bytes > maxBytes) throw new Error('The record ledger exceeds the 8 MiB recovery snapshot limit.');
      const records = this.#db.prepare(`SELECT rowid AS ordinal, kind, id, payload FROM records WHERE ${where} ORDER BY rowid`).all();
      const result = Buffer.from(JSON.stringify({ format: 'lumen-records-v1', records }), 'utf8');
      if (result.length > maxBytes) throw new Error('The record ledger exceeds the recovery snapshot limit.');
      this.#db.exec('COMMIT');
      return result;
    } catch (error) { this.#db.exec('ROLLBACK'); throw error; }
  }

  close() {
    if (!this.#closed) {
      this.#db.close();
      this.#closed = true;
    }
  }
}

export default Store;
