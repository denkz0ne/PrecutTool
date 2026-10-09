const fs = require('node:fs');
const path = require('node:path');
const yaml = require('yaml');

function loadLegacySource(selectedPath) {
  const resolvedPath = path.resolve(selectedPath);
  const extension = path.extname(resolvedPath).toLowerCase();
  if (['.sqlite', '.sqlite3', '.db'].includes(extension)) {
    return { databasePath: resolvedPath, config: null };
  }
  if (!['.yaml', '.yml'].includes(extension)) {
    throw new Error('Choose a legacy pipeline.yaml file or SQLite database.');
  }

  const config = yaml.parse(fs.readFileSync(resolvedPath, 'utf8'));
  if (!config || typeof config !== 'object' || Array.isArray(config)) {
    throw new Error('The selected legacy pipeline file is empty or invalid.');
  }
  const database = config.paths?.database || 'data/blockfront_highlights.sqlite';
  const projectRoot = path.resolve(path.dirname(resolvedPath), '..');
  return {
    databasePath: path.isAbsolute(database) ? database : path.resolve(projectRoot, database),
    config,
  };
}

module.exports = { loadLegacySource };
