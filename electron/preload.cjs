const { contextBridge, ipcRenderer } = require('electron');
const versionArgument = process.argv.find(argument => argument.startsWith('--precuttool-version='));

contextBridge.exposeInMainWorld('precutToolDesktop', Object.freeze({
  platform: process.platform,
  version: versionArgument ? versionArgument.slice('--precuttool-version='.length) : 'dev',
  restoreDatabase: () => ipcRenderer.invoke('precuttool:restore-database'),
  clearTemporaryCache: () => ipcRenderer.invoke('precuttool:clear-temporary-cache'),
  revealLibraryItem: (kind, id) => ipcRenderer.invoke('precuttool:reveal-library-item', kind, id),
  onInterfaceScaleStep: callback => {
    const handler = (_event, step) => callback(step);
    ipcRenderer.on('precuttool:interface-scale-step', handler);
    return () => ipcRenderer.removeListener('precuttool:interface-scale-step', handler);
  },
}));
