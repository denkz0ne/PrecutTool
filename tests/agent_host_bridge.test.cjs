const assert = require('node:assert/strict');
const { test } = require('node:test');
const { createAgentHostBridge } = require('../electron/agent-host-bridge.cjs');

test('dispatches only authorized actions over the loopback host bridge', async () => {
  const bridge = await createAgentHostBridge({
    restore_database: async args => ({ ok: true, source_path: args.source_path }),
  }, 'a'.repeat(64));
  try {
    const response = await fetch(bridge.url, {
      method: 'POST',
      headers: {
        Authorization: 'Bearer ' + bridge.token,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ action: 'restore_database', arguments: { source_path: 'C:/backup.sqlite' } }),
    });
    assert.equal(response.status, 200);
    assert.deepEqual(await response.json(), { ok: true, source_path: 'C:/backup.sqlite' });
  } finally {
    await bridge.close();
  }
});

test('rejects unauthorized and unknown calls without running host actions', async () => {
  let calls = 0;
  const bridge = await createAgentHostBridge({ restart_application: async () => { calls++; return { ok: true }; } }, 'b'.repeat(64));
  try {
    const headers = { 'Content-Type': 'application/json' };
    const denied = await fetch(bridge.url, {
      method: 'POST', headers,
      body: JSON.stringify({ action: 'restart_application', arguments: {} }),
    });
    assert.equal(denied.status, 401);
    const unknown = await fetch(bridge.url, {
      method: 'POST', headers: { ...headers, Authorization: 'Bearer ' + bridge.token },
      body: JSON.stringify({ action: 'constructor', arguments: {} }),
    });
    assert.equal(unknown.status, 400);
    assert.equal(calls, 0);
  } finally {
    await bridge.close();
  }
});

test('returns useful errors from host operations', async () => {
  const bridge = await createAgentHostBridge({
    restore_database: async () => { const error = new Error('restore preflight refused'); error.statusCode = 409; throw error; },
  }, 'c'.repeat(64));
  try {
    const response = await fetch(bridge.url, {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + bridge.token, 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'restore_database', arguments: {} }),
    });
    assert.equal(response.status, 409);
    assert.deepEqual(await response.json(), { detail: 'restore preflight refused' });
  } finally {
    await bridge.close();
  }
});
