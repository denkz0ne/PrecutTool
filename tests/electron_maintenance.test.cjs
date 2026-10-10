const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const { clearChromiumCache } = require('../electron/maintenance.cjs');

const names = ['Cache', 'Code Cache', 'GPUCache', 'GrShaderCache', 'ShaderCache', 'GPUPersistentCache'];

test('clears only exact Chromium cache directories and session cache', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'precut-cache-'));
  try {
    for (const name of names) { fs.mkdirSync(path.join(root, name)); fs.writeFileSync(path.join(root, name, 'item'), 'cache'); }
    const protectedPaths = ['data/precuttool.sqlite', 'config/pipeline.yaml', 'Local Storage/leveldb/keep', 'backups/keep.sqlite', 'media/keep.mp4', 'projects/keep.veg'];
    for (const item of protectedPaths) { const target = path.join(root, item); fs.mkdirSync(path.dirname(target), { recursive: true }); fs.writeFileSync(target, 'keep'); }
    let sessionCleared = false;
    const result = await clearChromiumCache(root, async () => { sessionCleared = true; });
    assert.equal(sessionCleared, true);
    assert.deepEqual(result.failed, []);
    assert.deepEqual(result.cleared.sort(), [...names, 'session'].sort());
    for (const name of names) assert.equal(fs.existsSync(path.join(root, name)), false);
    for (const item of protectedPaths) assert.equal(fs.readFileSync(path.join(root, item), 'utf8'), 'keep');
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
});

test('absent cache directories count as cleared', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'precut-cache-'));
  try { const result = await clearChromiumCache(root, async () => {}); assert.deepEqual(result.failed, []); }
  finally { fs.rmSync(root, { recursive: true, force: true }); }
});

test('reports a blocked delete and rejects symlink cache targets without touching their destination', async t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'precut-cache-'));
  const outside = fs.mkdtempSync(path.join(os.tmpdir(), 'precut-outside-'));
  try {
    fs.writeFileSync(path.join(outside, 'sentinel'), 'keep');
    fs.symlinkSync(outside, path.join(root, 'Cache'), 'junction');
    const original = fs.promises.rm;
    fs.promises.rm = async function(target, options) { if (path.basename(target) === 'Code Cache') throw new Error('blocked'); return original.call(this, target, options); };
    fs.mkdirSync(path.join(root, 'Code Cache'));
    try {
      const result = await clearChromiumCache(root, async () => {});
      assert.ok(result.failed.includes('Cache'));
      assert.ok(result.failed.includes('Code Cache'));
      assert.equal(fs.readFileSync(path.join(outside, 'sentinel'), 'utf8'), 'keep');
    } finally { fs.promises.rm = original; }
  } finally { fs.rmSync(root, { recursive: true, force: true }); fs.rmSync(outside, { recursive: true, force: true }); }
});
