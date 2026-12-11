import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createApp } from '../src/server.mjs';
import { encodeFragments, decodeFragments } from '../src/braid-codec.mjs';


test('bundled weights reply through HTTP and save their output', { skip: !process.env.LUMEN2_PYTHON }, async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'lumen2-chat-'));
  const app = createApp({ dataDir: dir, agentOptions: {
    pythonPath: process.env.LUMEN2_PYTHON,

  } });
  try {
    await new Promise(resolve => app.server.listen(0, '127.0.0.1', resolve));
    const base = `http://127.0.0.1:${app.server.address().port}`;
    const state = await (await fetch(`${base}/api/state`)).json();
    assert.equal(state.chat.available, true);
    assert.equal(state.settings.ecologyMode, 'ecology');
    const response = await fetch(`${base}/api/chat`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Lumen-Token': state.csrf },
      body: JSON.stringify({ message: 'Hello, my name is Robin.' }),
    });
    const result = await response.json();
    assert.equal(response.status, 200, JSON.stringify(result));
    assert.ok(result.message.content.trim().length > 0);
    assert.equal(result.message.generation.ecologyMode, 'ecology');
    assert.ok(app.store.list('messages').some(m => m.content === result.message.content));
  } finally {
    await app.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('fresh source-only workspace opens, rejects unauthorized writes, and retains notes', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'lumen2-beta-'));
  const options = { dataDir: dir, agentOptions: { pythonPath: path.join(dir, 'absent-python'), manifestPath: path.join(dir, 'absent-manifest.json') } };
  let app;
  try {
    app = createApp(options);
    await new Promise(resolve => app.server.listen(0, '127.0.0.1', resolve));
    const base = `http://127.0.0.1:${app.server.address().port}`;
    const state = await (await fetch(`${base}/api/state`)).json();
    assert.equal(state.chat.available, false);
    assert.ok(state.chat.reason);
    assert.equal(app.store.list('sources').length, 0);
    assert.match(await (await fetch(base)).text(), /Super Early Beta 1.0/);
    assert.equal((await fetch(`${base}/api/state`, { headers: { Origin: 'https://example.invalid' } })).status, 403);
    assert.equal((await fetch(`${base}/api/memory`, { method: 'POST', body: '{}' })).status, 403);
    const response = await fetch(`${base}/api/memory`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Lumen-Token': state.csrf },
      body: JSON.stringify({ title: 'Packaging fixture', text: 'Keep this note after restarting.' }),
    });
    assert.equal(response.status, 200);
    const note = await response.json();
    await app.close(); app = null;
    app = createApp(options);
    await new Promise(resolve => app.server.listen(0, '127.0.0.1', resolve));
    assert.equal(app.store.get('memories', note.id).text, 'Keep this note after restarting.');
  } finally {
    if (app) await app.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('each three-of-five fragment subset restores the exact payload', () => {
  const payload = Buffer.from('Beta recovery fixture: memory survives two missing fragments. ✦');
  const fragments = encodeFragments(payload);
  let cases = 0;
  for (let a = 0; a < 3; a++) for (let b = a + 1; b < 4; b++) for (let c = b + 1; c < 5; c++) {
    const selected = [a, b, c].map(index => ({ index, bytes: fragments[index] }));
    assert.deepEqual(decodeFragments(selected, payload.length), payload);
    cases++;
  }
  assert.equal(cases, 10);
  assert.throws(() => decodeFragments([{ index: 0, bytes: fragments[0] }], payload.length));
});
