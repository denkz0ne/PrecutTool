const fs = require('node:fs');
const path = require('node:path');

function mediaToolsIn(directory) {
  if (!directory || !path.isAbsolute(directory)) return null;
  const tools = {
    ffmpeg: path.join(directory, 'ffmpeg.exe'),
    ffprobe: path.join(directory, 'ffprobe.exe'),
  };
  return hasMediaTools(tools) ? tools : null;
}

function hasMediaTools({ ffmpeg, ffprobe }) {
  return [ffmpeg, ffprobe].every(file => {
    if (typeof file !== 'string' || !path.isAbsolute(file)) return false;
    try {
      return fs.statSync(file).isFile();
    } catch {
      return false;
    }
  });
}

function findMediaTools(config, { searchPath = process.env.PATH || '', resourcesPath } = {}) {
  const configured = config.paths || {};
  if (hasMediaTools(configured)) return { ffmpeg: configured.ffmpeg, ffprobe: configured.ffprobe };
  for (const entry of searchPath.split(path.delimiter)) {
    const tools = mediaToolsIn(entry.trim().replace(/^"|"$/g, ''));
    if (tools) return tools;
  }
  return resourcesPath ? mediaToolsIn(path.join(resourcesPath, 'ffmpeg')) : null;
}

module.exports = { findMediaTools, mediaToolsIn };
