const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const { loadLegacySource } = require('../electron/migration.cjs');
const { configureMediaTools } = require('../electron/media-tools.cjs');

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

test('preload exposes only the narrow database restore IPC operation', async () => {
  const preload = fs.readFileSync(path.join(__dirname, '../electron/preload.cjs'), 'utf8');
  const calls = [];
  let exposed;
  const electron = {
    contextBridge: { exposeInMainWorld: (_name, value) => { exposed = value; } },
    ipcRenderer: { invoke: async (...args) => { calls.push(args); return { ok: true }; } },
  };
  vm.runInNewContext(preload, {
    require: id => { assert.equal(id, 'electron'); return electron; },
    process: { platform: 'win32', argv: ['app', '--precuttool-version=0.4.0'] },
  });

  assert.equal(typeof exposed.restoreDatabase, 'function');
  assert.equal(typeof exposed.clearTemporaryCache, 'function');
  assert.deepEqual(await exposed.restoreDatabase(), { ok: true });
  assert.deepEqual(await exposed.clearTemporaryCache(), { ok: true });
  assert.deepEqual(calls, [['precuttool:restore-database'], ['precuttool:clear-temporary-cache']]);
  assert.equal(exposed.deletePath, undefined);
});

test('packaged app supports an explicit isolated user-data profile before startup', () => {
  const main = fs.readFileSync(path.resolve(__dirname, '../electron/main.cjs'), 'utf8');
  assert.match(main, /PRECUTTOOL_USER_DATA[\s\S]*?app\.setPath\('userData', isolatedUserData\)/);
});

test('packaged runtime uses bundled FFmpeg tools while development keeps configured paths', () => {
  const packaged = configureMediaTools({ paths: { ffmpeg: 'external-ffmpeg', ffprobe: 'external-ffprobe' } }, {
    packaged: true,
    resourcesPath: 'C:\\Program Files\\PrecutTool\\resources',
  });
  assert.equal(packaged.paths.ffmpeg, path.join('C:\\Program Files\\PrecutTool\\resources', 'ffmpeg', 'ffmpeg.exe'));
  assert.equal(packaged.paths.ffprobe, path.join('C:\\Program Files\\PrecutTool\\resources', 'ffmpeg', 'ffprobe.exe'));
  const development = { paths: { ffmpeg: 'configured-ffmpeg', ffprobe: 'configured-ffprobe' } };
  assert.equal(configureMediaTools(development, { packaged: false, resourcesPath: 'unused' }), development);
  assert.equal(development.paths.ffmpeg, 'configured-ffmpeg');
  assert.equal(development.paths.ffprobe, 'configured-ffprobe');
});
