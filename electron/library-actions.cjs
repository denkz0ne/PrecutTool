const path = require('node:path');

async function revealRegisteredItem({ kind, id, resolvePath, exists, shell }) {
  if (!['video', 'clip', 'render', 'project'].includes(kind) || !Number.isSafeInteger(id) || id < 1) {
    throw new Error('Unsupported library item.');
  }
  const registered = await resolvePath(kind, id);
  if (typeof registered !== 'string' || !path.isAbsolute(registered) || !exists(registered)) {
    throw new Error('Registered file or folder is missing.');
  }
  if (kind === 'project') {
    const error = await shell.openPath(registered);
    if (error) throw new Error(error);
  } else shell.showItemInFolder(registered);
  return { ok: true };
}
module.exports = { revealRegisteredItem };
