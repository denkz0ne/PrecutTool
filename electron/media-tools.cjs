const path = require('node:path');

function configureMediaTools(config, { packaged, resourcesPath }) {
  if (!packaged) return config;
  config.paths = config.paths || {};
  const root = path.join(resourcesPath, 'ffmpeg');
  config.paths.ffmpeg = path.join(root, 'ffmpeg.exe');
  config.paths.ffprobe = path.join(root, 'ffprobe.exe');
  return config;
}

module.exports = { configureMediaTools };
