const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const { loadLegacySource } = require('../electron/migration.cjs');

test('resolves the legacy database relative to the legacy project root and retains settings', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'PrecutTool legacy '));
  try {
    const configPath = path.join(root, 'config', 'pipeline.yaml');
    fs.mkdirSync(path.dirname(configPath), { recursive: true });
    fs.writeFileSync(configPath, 'paths:\n  database: data/old.sqlite\n  ffmpeg: tools/ffmpeg.exe\n');
    const result = loadLegacySource(configPath);
    assert.equal(result.databasePath, path.join(root, 'data', 'old.sqlite'));
    assert.equal(result.config.paths.ffmpeg, 'tools/ffmpeg.exe');
  } finally {
    const tempRoot = path.resolve(os.tmpdir());
    const target = path.resolve(root);
    assert.ok(target.startsWith(tempRoot + path.sep), 'temporary test path must remain under the OS temp directory');
    fs.rmSync(target, { recursive: true, force: true });
  }
});

test('accepts a selected SQLite database without assuming a legacy config path', () => {
  const selected = path.resolve('old projects', 'capture.sqlite');
  assert.deepEqual(loadLegacySource(selected), { databasePath: selected, config: null });
});

test('rejects unrelated file types before migration begins', () => {
  assert.throws(() => loadLegacySource('recording.mp4'), /pipeline\.yaml file or SQLite database/);
});
