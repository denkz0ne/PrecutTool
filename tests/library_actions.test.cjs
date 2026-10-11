const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { revealRegisteredItem } = require('../electron/library-actions.cjs');

test('reveal resolves only registered IDs and validates before invoking Explorer', async () => {
  const calls = [], registered = path.resolve('synthetic.mp4');
  const options = { kind: 'clip', id: 2, resolvePath: async (kind,id) => { calls.push([kind,id]); return registered; }, exists: () => true, shell: { showItemInFolder: value => calls.push(value), openPath: async value => { calls.push(value); return ''; } } };
  assert.deepEqual(await revealRegisteredItem(options), { ok: true });
  assert.deepEqual(calls, [['clip',2],registered]);
  for (const change of [{kind:'arbitrary'}, {id:'2'}, {id:0}, {id:1.2}]) {
    await assert.rejects(revealRegisteredItem({...options,...change}), /Unsupported/);
  }
  await assert.rejects(revealRegisteredItem({...options,resolvePath:async()=> 'relative.mp4'}), /missing/);
  await assert.rejects(revealRegisteredItem({...options,exists:()=> false}), /missing/);
  assert.equal(calls.filter(value => typeof value === 'string').length, 1);
  await revealRegisteredItem({...options,kind:'project'});
  await assert.rejects(revealRegisteredItem({...options,kind:'project',shell:{openPath:async()=> 'Access denied'}}), /Access denied/);
});
