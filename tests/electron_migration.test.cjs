const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const { loadLegacySource } = require('../electron/migration.cjs');
const { findMediaTools, mediaToolsIn } = require('../electron/media-tools.cjs');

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

test('media tools prefer an explicit pair, then PATH, then an older bundled pair', t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'PrecutTool media tools '));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const makeTools = directory => {
    fs.mkdirSync(directory, { recursive: true });
    for (const name of ['ffmpeg.exe', 'ffprobe.exe']) fs.writeFileSync(path.join(directory, name), '');
    return mediaToolsIn(directory);
  };
  const resourcesPath = path.join(root, 'resources');
  const bundled = makeTools(path.join(resourcesPath, 'ffmpeg'));
  const system = makeTools(path.join(root, 'system'));
  const configured = makeTools(path.join(root, 'configured'));
  const incomplete = path.join(root, 'configured', 'ffmpeg.exe');
  const searchPath = ['relative', `"${path.dirname(system.ffmpeg)}"`].join(path.delimiter);
  assert.deepEqual(findMediaTools({ paths: configured }, { searchPath, resourcesPath }), configured);
  assert.deepEqual(findMediaTools({ paths: { ffmpeg: incomplete } }, { searchPath, resourcesPath }), system);
  assert.deepEqual(findMediaTools({}, { searchPath: '', resourcesPath }), bundled);
  assert.equal(findMediaTools({}, { searchPath: 'relative' }), null);
  assert.equal(mediaToolsIn(root), null);
});

test('missing media tools offer a download, validate the chosen folder and allow skipping', async () => {
  const main = fs.readFileSync(path.resolve(__dirname, '../electron/main.cjs'), 'utf8');
  const source = main.slice(main.indexOf('async function chooseMediaTools()'), main.indexOf('async function chooseLegacySource()'));
  const tools = { ffmpeg: 'selected ffmpeg', ffprobe: 'selected ffprobe' };
  const downloads = [];
  const responses = [1, 0, 0, 2];
  const directories = ['invalid', 'valid'];
  const warnings = [];
  const choose = vm.runInNewContext(source + '\nchooseMediaTools', {
    dialog: {
      showMessageBox: async options => {
        if (options.type === 'warning') {
          warnings.push(options.message);
          return { response: 0 };
        }
        return { response: responses.shift() };
      },
      showOpenDialog: async () => ({ canceled: false, filePaths: [directories.shift()] }),
    },
    mediaToolsIn: directory => directory === 'valid' ? tools : null,
    shell: { openExternal: async url => downloads.push(url) },
  });
  assert.equal(await choose(), tools);
  assert.equal(await choose(), null);
  assert.deepEqual(downloads, ['https://ffmpeg.org/download.html']);
  assert.equal(warnings.length, 1);
});
