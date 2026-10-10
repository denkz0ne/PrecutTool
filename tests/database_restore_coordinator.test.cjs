const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');

function getCoordinator() {
  const modulePath = path.resolve(__dirname, '../electron/database-restore.cjs');
  assert.ok(fs.existsSync(modulePath), 'database restore coordinator is not implemented');
  return require(modulePath).coordinateDatabaseRestore;
}

function successfulDependencies(order) {
  return {
    preflight: async () => { order.push('preflight'); return { ready: true, reasons: [] }; },
    stopBackend: async () => { order.push('stop'); },
    restore: async source => { order.push(`restore:${source}`); return { snapshot_path: 'snapshot.sqlite', quarantined_sidecars: ['old-wal'] }; },
    startBackend: async () => { order.push('start'); },
    checkBackendHealth: async () => { order.push('health'); },
    rollback: async () => { order.push('rollback'); return ['failed-wal']; },
    finalize: async paths => { order.push(`finalize:${paths.join(',')}`); },
  };
}

test('a busy preflight prevents shutdown and restore', async () => {
  const coordinateDatabaseRestore = getCoordinator();
  const order = [];
  const dependencies = successfulDependencies(order);
  dependencies.preflight = async () => { order.push('preflight'); return { ready: false, reasons: ['detection active'] }; };

  const result = await coordinateDatabaseRestore('backup.sqlite', dependencies);

  assert.deepEqual(order, ['preflight']);
  assert.equal(result.ok, false);
  assert.deepEqual(result.reasons, ['detection active']);
});

test('successful restore stops, swaps, restarts, validates, and finalizes in order', async () => {
  const coordinateDatabaseRestore = getCoordinator();
  const order = [];

  const result = await coordinateDatabaseRestore('backup.sqlite', successfulDependencies(order));

  assert.deepEqual(order, ['preflight', 'stop', 'restore:backup.sqlite', 'start', 'health', 'finalize:old-wal']);
  assert.deepEqual(result, { ok: true, rolledBack: false });
});

test('failed restored startup rolls back and verifies the original database before cleanup', async () => {
  const coordinateDatabaseRestore = getCoordinator();
  const order = [];
  const dependencies = successfulDependencies(order);
  dependencies.stopBackendAfterFailure = async () => { order.push('stop-after-failure'); };
  let healthChecks = 0;
  dependencies.checkBackendHealth = async () => {
    order.push('health');
    if (++healthChecks === 1) throw new Error('new database failed startup');
  };

  const result = await coordinateDatabaseRestore('backup.sqlite', dependencies);

  assert.deepEqual(order, [
    'preflight', 'stop', 'restore:backup.sqlite', 'start', 'health', 'stop-after-failure', 'rollback', 'start', 'health',
    'finalize:old-wal,failed-wal',
  ]);
  assert.equal(result.ok, false);
  assert.equal(result.rolledBack, true);
});

test('rollback failure leaves the backend stopped and recovery artifacts unfinalized', async () => {
  const coordinateDatabaseRestore = getCoordinator();
  const order = [];
  const dependencies = successfulDependencies(order);
  dependencies.checkBackendHealth = async () => { order.push('health'); throw new Error('startup failed'); };
  dependencies.rollback = async () => { order.push('rollback'); throw new Error('rollback failed'); };

  const result = await coordinateDatabaseRestore('backup.sqlite', dependencies);

  assert.deepEqual(order, ['preflight', 'stop', 'restore:backup.sqlite', 'start', 'health', 'stop', 'rollback']);
  assert.equal(result.ok, false);
  assert.equal(result.manualRecoveryRequired, true);
});

test('restore command failure restarts the unchanged database and reports the error', async () => {
  const coordinateDatabaseRestore = getCoordinator();
  const order = [];
  const dependencies = successfulDependencies(order);
  dependencies.restore = async () => { order.push('restore'); throw new Error('backup rejected'); };

  const result = await coordinateDatabaseRestore('backup.sqlite', dependencies);

  assert.deepEqual(order, ['preflight', 'stop', 'restore', 'start', 'health']);
  assert.equal(result.ok, false);
  assert.equal(result.rolledBack, false);
});

test('backup picker cancellation does not show confirmation or begin restore', async () => {
  const chooseDatabaseBackup = getCoordinatorModule().chooseDatabaseBackup;
  assert.equal(typeof chooseDatabaseBackup, 'function', 'backup picker flow is not implemented');
  const calls = [];

  const selected = await chooseDatabaseBackup({
    showOpenDialog: async () => { calls.push('picker'); return { canceled: true, filePaths: [] }; },
    showMessageBox: async () => { calls.push('confirm'); return { response: 0 }; },
  }, null);

  assert.equal(selected, null);
  assert.deepEqual(calls, ['picker']);
});

test('database restore requires a final confirmation and returns only the chosen backup path', async () => {
  const chooseDatabaseBackup = getCoordinatorModule().chooseDatabaseBackup;
  assert.equal(typeof chooseDatabaseBackup, 'function', 'backup picker flow is not implemented');
  const calls = [];
  const selected = await chooseDatabaseBackup({
    showOpenDialog: async (_parent, options) => {
      calls.push(['picker', options.properties, options.filters[0].extensions]);
      return { canceled: false, filePaths: ['C:\\synthetic\\backup.sqlite'] };
    },
    showMessageBox: async (_parent, options) => {
      calls.push(['confirm', options.buttons, options.defaultId]);
      return { response: 0 };
    },
  }, null);

  assert.equal(selected, 'C:\\synthetic\\backup.sqlite');
  assert.deepEqual(calls, [
    ['picker', ['openFile'], ['sqlite', 'sqlite3', 'db']],
    ['confirm', ['Restore and restart', 'Cancel'], 1],
  ]);
});

function getCoordinatorModule() {
  const modulePath = path.resolve(__dirname, '../electron/database-restore.cjs');
  assert.ok(fs.existsSync(modulePath), 'database restore coordinator is not implemented');
  return require(modulePath);
}
