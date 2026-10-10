const { contextBridge, ipcRenderer } = require('electron');
const versionArgument = process.argv.find(argument => argument.startsWith('--precuttool-version='));

contextBridge.exposeInMainWorld('precutToolDesktop', Object.freeze({
  platform: process.platform,
  version: versionArgument ? versionArgument.slice('--precuttool-version='.length) : 'dev',
  restoreDatabase: () => ipcRenderer.invoke('precuttool:restore-database'),
  clearTemporaryCache: () => ipcRenderer.invoke('precuttool:clear-temporary-cache'),
}));
