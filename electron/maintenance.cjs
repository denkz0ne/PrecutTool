const fs = require('node:fs');
const path = require('node:path');

const CACHE_DIRECTORIES = Object.freeze([
  'Cache', 'Code Cache', 'GPUCache', 'GrShaderCache', 'ShaderCache', 'GPUPersistentCache',
]);

async function clearChromiumCache(profilePath, clearSessionCache) {
  const profile = path.resolve(profilePath);
  const cleared = [];
  const failed = [];
  try {
    await clearSessionCache();
    cleared.push('session');
  } catch {
    failed.push('session');
  }

  for (const name of CACHE_DIRECTORIES) {
    const target = path.resolve(profile, name);
    if (path.dirname(target) !== profile || path.basename(target) !== name) {
      failed.push(name);
      continue;
    }
    try {
      const info = await fs.promises.lstat(target).catch(error => error.code === 'ENOENT' ? null : Promise.reject(error));
      if (info?.isSymbolicLink()) throw new Error('Cache target is a symbolic link.');
      if (info && !(info.isDirectory() || info.isFile())) throw new Error('Cache target is not a regular directory.');
      if (info) await fs.promises.rm(target, { recursive: true, force: false });
      cleared.push(name);
    } catch {
      failed.push(name);
    }
  }
  return { cleared, failed };
}

module.exports = { CACHE_DIRECTORIES, clearChromiumCache };
