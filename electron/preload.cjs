const { contextBridge } = require('electron');

contextBridge.exposeInMainWorld('precutToolDesktop', Object.freeze({
  platform: process.platform,
  version: '0.1.0-dev',
}));
