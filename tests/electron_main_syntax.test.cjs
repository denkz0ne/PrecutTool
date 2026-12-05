const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');

const mainPath = path.join(__dirname, '..', 'electron', 'main.cjs');
const mainSource = fs.readFileSync(mainPath, 'utf8');

function assertValidMainProcess(source, filename) {
  assert.doesNotThrow(() => new vm.Script(source, { filename }));
  assert.equal(source.includes('\\`'), false, 'template delimiters must not be escaped in executable source');
  assert.ok(source.includes('const DEFAULT_SERVICE_PORT = 58545;'));
  assert.ok(source.includes("server.listen(DEFAULT_SERVICE_PORT, '127.0.0.1'"));
  assert.equal(source.includes('server.listen(0,'), false, 'the local endpoint must not move to a random port');
  assert.ok(source.includes('let token = settings.enabled ? prior.token : "";'));
  assert.ok(source.includes('settings.enabled && (!token || settings.rotate)'));
}

test('Electron main process syntax and stable MCP connection settings', () => {
  assertValidMainProcess(mainSource, mainPath);
});

if (process.env.PRECUTTOOL_APP_ASAR) {
  const { extractFile } = require('@electron/asar');
  const archivePath = path.resolve(process.env.PRECUTTOOL_APP_ASAR);
  test('packaged Electron main process parses and keeps the configured endpoint', () => {
    const source = extractFile(archivePath, 'electron/main.cjs').toString('utf8');
    assertValidMainProcess(source, archivePath + '!/electron/main.cjs');
  });
}
