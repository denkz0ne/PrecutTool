const { app, BrowserWindow, dialog, ipcMain, shell, Menu, nativeTheme, safeStorage, clipboard } = require('electron');
const { spawn, spawnSync } = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');
const yaml = require('yaml');
const { loadLegacySource } = require('./migration.cjs');
const { findMediaTools, mediaToolsIn } = require('./media-tools.cjs');
const { chooseDatabaseBackup, coordinateDatabaseRestore } = require('./database-restore.cjs');
const { clearChromiumCache } = require('./maintenance.cjs');
const { createAgentHostBridge } = require('./agent-host-bridge.cjs');
const APP_VERSION = require('../package.json').version;
const DEFAULT_SERVICE_PORT = 58545;

if (process.env.PRECUTTOOL_USER_DATA) {
  const isolatedUserData = path.resolve(process.env.PRECUTTOOL_USER_DATA);
  fs.mkdirSync(isolatedUserData, { recursive: true });
  app.setPath('userData', isolatedUserData);
}

let backend = null;
let agentHostBridge = null;
let authToken = null;
let appWindow = null;
let baseUrl = null;
let runtimeConfigPath = null;
let activePort = null;
let allowWindowClose = false;
let allowAppQuit = false;
let closingContextPromise = null;

function persistClosingContext() {
  if (closingContextPromise) return closingContextPromise;
  closingContextPromise = (async () => {
    if (!appWindow || appWindow.isDestroyed()) return;
    let timer;
    try {
      await Promise.race([
        appWindow.webContents.executeJavaScript('window.flushDesktopContext?.()'),
        new Promise(resolve => { timer = setTimeout(resolve, 2500); }),
      ]);
    } catch (error) {
      console.warn('Could not flush the final review context:', error.message);
    } finally {
      clearTimeout(timer);
    }
  })();
  return closingContextPromise;
}

function listenPort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once('error', error => {
      if (error.code === 'EADDRINUSE') {
        reject(new Error("PrecutTool's stable local service port " + DEFAULT_SERVICE_PORT + " is already in use. Close the other app using it and restart PrecutTool."));
        return;
      }
      reject(error);
    });
    server.listen(DEFAULT_SERVICE_PORT, '127.0.0.1', () => {
      const port = server.address().port;
      server.close(error => error ? reject(error) : resolve(port));
    });
  });
}

async function prepareConfig(port) {
  const appData = app.getPath('userData');
  const configDir = path.join(appData, 'config');
  const dataDir = path.join(appData, 'data');
  fs.mkdirSync(configDir, { recursive: true });
  fs.mkdirSync(dataDir, { recursive: true });
  const userConfigPath = path.join(configDir, 'pipeline.yaml');
  const databasePath = path.join(dataDir, 'precuttool.sqlite');
  const examplePath = app.isPackaged
    ? path.join(process.resourcesPath, 'pipeline.example.yaml')
    : path.join(app.getAppPath(), 'config', 'pipeline.example.yaml');
  const newConfig = !fs.existsSync(userConfigPath);
  let config = yaml.parse(fs.readFileSync(newConfig ? examplePath : userConfigPath, 'utf8')) || {};
  const legacy = newConfig && !fs.existsSync(databasePath) ? await chooseLegacySource() : null;
  let chosenTools = null;
  let mediaTools = app.isPackaged ? findMediaTools(legacy?.config || config, { resourcesPath: process.resourcesPath }) : null;
  if (app.isPackaged && !mediaTools) {
    chosenTools = await chooseMediaTools();
    mediaTools = chosenTools;
  }
  if (legacy) {
    if (!fs.existsSync(legacy.databasePath)) {
      throw new Error('The selected legacy configuration points to a database that does not exist. No data was copied.');
    }
    const counts = migrateLegacyDatabase(legacy.databasePath, databasePath, mediaTools?.ffprobe ?? config.paths?.ffprobe);
    config = legacy.config || config;
    await dialog.showMessageBox({
      type: 'info',
      title: 'PrecutTool projects copied',
      message: 'Your previous projects were copied into this app profile.',
      detail: `${counts.projects} projects, ${counts.videos} videos, ${counts.events} events and ${counts.highlights} clips were copied. The original database was left in place.`,
      buttons: ['Continue'],
    });
  }
  config.paths = config.paths || {};
  if (chosenTools) Object.assign(config.paths, chosenTools);
  if (newConfig || chosenTools) fs.writeFileSync(userConfigPath, yaml.stringify(config), 'utf8');
  config.paths.database = databasePath;
  config.paths.export_json = path.join(dataDir, 'highlights.json');
  config.paths.vegas_json = path.join(dataDir, 'vegas_approved_highlights.json');
  config.paths.sources = config.paths.sources || [];
  if (app.isPackaged) {
    const missingToolsPath = path.join(process.resourcesPath, 'ffmpeg');
    Object.assign(config.paths, mediaTools || {
      ffmpeg: path.join(missingToolsPath, 'ffmpeg.exe'),
      ffprobe: path.join(missingToolsPath, 'ffprobe.exe'),
    });
  }
  config.review = { ...(config.review || {}), host: '127.0.0.1', port };
  const runtimeConfig = path.join(configDir, 'runtime.yaml');
  fs.writeFileSync(runtimeConfig, yaml.stringify(config), 'utf8');
  return { runtimeConfig, appData, port };
}

async function chooseMediaTools() {
  for (;;) {
    const { response } = await dialog.showMessageBox({
      type: 'info',
      title: 'PrecutTool media tools',
      message: 'FFmpeg and FFprobe are needed for video scanning, thumbnails and detection.',
      detail: 'Download a Windows build and select its bin folder, or continue to the library with limited media features.',
      buttons: ['Choose folder', 'Get FFmpeg', 'Continue without'],
      cancelId: 2,
    });
    if (response === 2) return null;
    if (response === 1) {
      await shell.openExternal('https://ffmpeg.org/download.html');
      continue;
    }
    const selection = await dialog.showOpenDialog({ title: 'Select the FFmpeg bin folder', properties: ['openDirectory'] });
    if (selection.canceled) continue;
    const tools = mediaToolsIn(selection.filePaths[0]);
    if (tools) return tools;
    await dialog.showMessageBox({
      type: 'warning',
      title: 'FFmpeg tools not found',
      message: 'Choose a folder that contains both ffmpeg.exe and ffprobe.exe.',
    });
  }
}

async function chooseLegacySource() {
  if (process.env.PRECUTTOOL_SKIP_LEGACY_IMPORT_PROMPT === '1') return null;
  const answer = await dialog.showMessageBox({
    type: 'question',
    title: 'Import existing PrecutTool projects?',
    message: 'Do you want to continue with projects from your previous installation?',
    detail: 'PrecutTool copies the selected SQLite database into this app profile and leaves the original database untouched. You can choose the old pipeline.yaml file or the SQLite database directly.',
    buttons: ['Choose previous files', 'Start with an empty profile'],
    defaultId: 0,
    cancelId: 1,
  });
  if (answer.response !== 0) return null;

  const selection = await dialog.showOpenDialog({
    title: 'Select previous PrecutTool settings or database',
    properties: ['openFile'],
    filters: [
      { name: 'PrecutTool settings or database', extensions: ['yaml', 'yml', 'sqlite', 'sqlite3', 'db'] },
      { name: 'All files', extensions: ['*'] },
    ],
  });
  if (selection.canceled || selection.filePaths.length === 0) return null;
  return loadLegacySource(selection.filePaths[0]);
}

function migrateLegacyDatabase(sourcePath, destinationPath, ffprobePath) {
  const args = ['migrate-db', '--source', sourcePath, '--destination', destinationPath];
  if (ffprobePath) args.push('--ffprobe', ffprobePath);
  let result;
  if (app.isPackaged) {
    const executable = path.join(process.resourcesPath, 'server', 'PrecutToolServer.exe');
    result = spawnSync(executable, args, { encoding: 'utf8', windowsHide: true, timeout: 120000 });
  } else {
    const cwd = app.getAppPath();
    result = spawnSync('py', ['-3.12', '-m', 'bf_highlight.cli', ...args], {
      cwd,
      env: { ...process.env, PYTHONPATH: path.join(cwd, 'src') },
      encoding: 'utf8',
      windowsHide: true,
      timeout: 120000,
    });
  }
  if (result.error || result.status !== 0) {
    const detail = result.error?.message || result.stderr?.trim() || 'The migration helper failed.';
    throw new Error(`No legacy data was imported. ${detail}`);
  }
  try {
    return JSON.parse(result.stdout.trim());
  } catch {
    throw new Error('The migration helper returned an invalid verification report.');
  }
}

let activeMcp = null;
let activeMcpError = false;
const mcpPreferencesFile = () => path.join(app.getPath("userData"), "mcp-preferences.json");

function readMcpPreferences() {
  const file = mcpPreferencesFile();
  try {
    const saved = JSON.parse(fs.readFileSync(file, "utf8"));
    return { enabled: saved.enabled === true, token: typeof saved.token === "string" ? saved.token : "" };
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
    return { enabled: false, token: "" };
  }
}

function configuredMcp() {
  if (process.env.PRECUTTOOL_MCP_TOKEN) {
    const token = process.env.PRECUTTOOL_MCP_TOKEN;
    if (token.length < 32 || !/^[\x20-\x7e]+$/.test(token))
      throw new Error("The external MCP token must contain at least 32 printable ASCII characters.");
    return { token, fullControl: true, external: true };
  }
  const saved = readMcpPreferences();
  if (!saved.enabled) return null;
  if (!safeStorage.isEncryptionAvailable()) throw new Error("Windows credential encryption is not available.");
  const token = safeStorage.decryptString(Buffer.from(saved.token, "base64"));
  if (!/^[a-f0-9]{64}$/.test(token)) throw new Error("The stored MCP credential is invalid.");
  return { token, fullControl: true };
}

function mcpState() {
  const saved = readMcpPreferences();
  const externallyConfigured = Boolean(process.env.PRECUTTOOL_MCP_TOKEN);
  let desired;
  try { desired = configuredMcp(); } catch { /* The settings panel can rotate the credential. */ }
  const pending = activeMcp?.token !== desired?.token;
  const running = Boolean(activeMcp && backend && backend.exitCode === null);
  return {
    enabled: externallyConfigured || saved.enabled,
    fullControl: true,
    running,
    pending,
    externallyConfigured,
    problem: activeMcpError,
    endpoint: running ? baseUrl + "/agent/mcp" : null,
  };
}

function checkMcpSender(event) {
  if (!appWindow || event.sender !== appWindow.webContents || event.senderFrame !== appWindow.webContents.mainFrame)
    throw new Error("MCP preferences are available only in the PrecutTool window.");
}

ipcMain.handle("precuttool:mcp-state", event => { checkMcpSender(event); return mcpState(); });
ipcMain.handle("precuttool:mcp-save", (event, settings) => {
  checkMcpSender(event);
  if (process.env.PRECUTTOOL_MCP_TOKEN) throw new Error("MCP is configured by the launch environment.");
  if (!settings || typeof settings.enabled !== "boolean" || typeof settings.rotate !== "boolean")
    throw new Error("Invalid MCP preference values.");
  const prior = readMcpPreferences();
  let token = settings.enabled ? prior.token : "";
  if (settings.enabled && (!token || settings.rotate)) {
    if (!safeStorage.isEncryptionAvailable()) throw new Error("Windows credential encryption is not available.");
    token = safeStorage.encryptString(crypto.randomBytes(32).toString("hex")).toString("base64");
  }
  const file = mcpPreferencesFile();
  const tmp = file + "." + crypto.randomBytes(8).toString("hex") + ".tmp";
  try {
    fs.writeFileSync(tmp, JSON.stringify({ enabled: settings.enabled, token }), { flag: "wx" });
    fs.renameSync(tmp, file);
  } finally { fs.rmSync(tmp, { force: true }); }
  return mcpState();
});
ipcMain.handle("precuttool:mcp-copy", event => {
  checkMcpSender(event);
  const state = mcpState();
  if (!state.running || state.pending) throw new Error("Start or restart PrecutTool before copying the connection.");
  clipboard.writeText(JSON.stringify({ url: state.endpoint, headers: { Authorization: "Bearer " + activeMcp.token } }, null, 2));
});

function startBackend(runtimeConfig, port) {
  authToken = crypto.randomBytes(32).toString('hex');
  const env = { ...process.env, PRECUTTOOL_AUTH_TOKEN: authToken, PRECUTTOOL_PORT: String(port), PRECUTTOOL_VERSION: APP_VERSION, PRECUTTOOL_LICENSE_ROOT: app.isPackaged ? process.resourcesPath : app.getAppPath(), PRECUTTOOL_EXECUTABLE_ROOT: app.isPackaged ? path.dirname(process.execPath) : app.getAppPath() };
  activeMcp = null;
  activeMcpError = false;
  try { activeMcp = configuredMcp(); } catch {
    activeMcpError = true;
    delete env.PRECUTTOOL_MCP_TOKEN;
  }
  delete env.PRECUTTOOL_MCP_PERMISSIONS;
  delete env.PRECUTTOOL_HOST_BRIDGE_URL;
  delete env.PRECUTTOOL_HOST_BRIDGE_TOKEN;
  if (activeMcp) env.PRECUTTOOL_MCP_TOKEN = activeMcp.token;
  if (agentHostBridge) {
    env.PRECUTTOOL_HOST_BRIDGE_URL = agentHostBridge.url;
    env.PRECUTTOOL_HOST_BRIDGE_TOKEN = agentHostBridge.token;
  }
  if (app.isPackaged) {
    const executable = path.join(process.resourcesPath, 'server', 'PrecutToolServer.exe');
    backend = spawn(executable, ['--config', runtimeConfig, 'review'], { env, windowsHide: true, stdio: 'ignore' });
  } else {
    const cwd = app.getAppPath();
    env.PYTHONPATH = path.join(cwd, 'src');
    backend = spawn('py', ['-3.12', '-m', 'bf_highlight.cli', '--config', runtimeConfig, 'review'], { cwd, env, windowsHide: true, stdio: 'ignore' });
  }
  backend.on('error', error => console.error('PrecutTool backend failed to start:', error.message));
  return backend;
}

async function waitForBackend(url) {
  const deadline = Date.now() + 90000;
  while (Date.now() < deadline) {
    if (backend && backend.exitCode !== null) throw new Error('PrecutTool backend exited during startup.');
    try {
      const response = await fetch(url, { headers: { Authorization: `Bearer ${authToken}` }, signal: AbortSignal.timeout(1500) });
      if (response.ok) return;
    } catch { /* Continue while the sidecar starts. */ }
    await new Promise(resolve => setTimeout(resolve, 300));
  }
  throw new Error('PrecutTool could not start its local service. Check the app log.');
}

function createWindow() {
  nativeTheme.themeSource = 'dark';
  appWindow = new BrowserWindow({
    width: 1600,
    height: 1000,
    minWidth: 960,
    minHeight: 640,
    show: false,
    title: 'PrecutTool',
    backgroundColor: '#191a1c',
    autoHideMenuBar: true,
    icon: path.join(__dirname, 'assets', 'precuttool.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      additionalArguments: [`--precuttool-version=${APP_VERSION}`],
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
    },
  });
  const interfaceScale = step => appWindow?.webContents.send('precuttool:interface-scale-step', step);
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { role: 'fileMenu' }, { role: 'editMenu' },
    { label: 'View', submenu: [
        { label: 'Increase interface size', click: () => interfaceScale(0.05) },
        { label: 'Decrease interface size', click: () => interfaceScale(-0.05) },
        { label: 'Reset interface size', click: () => interfaceScale(0) },
      { type: 'separator' }, { role: 'togglefullscreen' },
    ] }, { role: 'windowMenu' },
  ]));
  appWindow.webContents.setZoomFactor(1);
  appWindow.webContents.setVisualZoomLevelLimits(1, 1);
  appWindow.webContents.session.webRequest.onBeforeSendHeaders(
    { urls: [`${baseUrl}/*`] },
    (details, callback) => {
      details.requestHeaders.Authorization = `Bearer ${authToken}`;
      callback({ requestHeaders: details.requestHeaders });
    },
  );
  appWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) shell.openExternal(url);
    return { action: 'deny' };
  });
  appWindow.webContents.on('will-navigate', (event, url) => {
    if (url !== baseUrl && url !== `${baseUrl}/`) event.preventDefault();
  });
  appWindow.once('ready-to-show', () => appWindow.show());
  appWindow.on('close', event => {
    if (allowWindowClose) return;
    event.preventDefault();
    persistClosingContext().then(() => {
      allowWindowClose = true;
      if (appWindow && !appWindow.isDestroyed()) appWindow.close();
    });
  });
  appWindow.on('closed', () => { appWindow = null; });
  appWindow.loadURL(baseUrl);
}

async function start() {
  activePort = await listenPort();
  baseUrl = `http://127.0.0.1:${activePort}`;
  const { runtimeConfig } = await prepareConfig(activePort);
  runtimeConfigPath = runtimeConfig;
  let mcpReady = false;
  try { mcpReady = Boolean(configuredMcp()); } catch { /* The backend reports invalid stored credentials in Settings. */ }
  if (mcpReady) {
    agentHostBridge = await createAgentHostBridge({
      restore_database: ({ source_path }) => restoreDatabaseFromPath(source_path),
      clear_temporary_cache: () => clearTemporaryCache(),
      reveal_library_item: ({ kind, record_id }) => revealLibraryItem(kind, record_id),
      restart_application: async () => {
        setTimeout(() => { app.relaunch(); app.quit(); }, 700);
        return { scheduled: true };
      },
    });
  }
  startBackend(runtimeConfigPath, activePort);
  await waitForBackend(`${baseUrl}/`);
  createWindow();
}

function waitForBackendExit(child, timeoutMs = 30000) {
  if (!child || child.exitCode !== null || child.signalCode !== null) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => finish(new Error('The local service did not stop cleanly. No database files were replaced.')), timeoutMs);
    const onExit = () => finish();
    const onError = error => finish(error);
    function finish(error) {
      clearTimeout(timer);
      child.removeListener('exit', onExit);
      child.removeListener('error', onError);
      if (error) reject(error);
      else resolve();
    }
    child.once('exit', onExit);
    child.once('error', onError);
  });
}

async function requestBackendShutdown() {
  const child = backend;
  if (!child || child.exitCode !== null) throw new Error('The local service is not running.');
  const response = await fetch(`${baseUrl}/api/system/shutdown-for-restore`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${authToken}` },
    signal: AbortSignal.timeout(10000),
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(Array.isArray(result.reasons) ? result.reasons.join(' ') : result.detail || 'The local service refused a safe shutdown.');
  }
  await waitForBackendExit(child);
  if (backend === child) backend = null;
}

async function stopBackendAfterRestoreFailure() {
  try {
    await requestBackendShutdown();
  } catch (shutdownError) {
    const child = backend;
    if (!child || child.exitCode !== null || child.signalCode !== null) {
      if (backend === child) backend = null;
      return;
    }
    child.kill();
    await waitForBackendExit(child, 10000);
    if (backend === child) backend = null;
  }
}

function runMaintenanceCommand(command, options = {}) {
  return new Promise((resolve, reject) => {
    const env = { ...process.env };
    let executable;
    let args;
    let cwd = app.getAppPath();
    if (app.isPackaged) {
      executable = path.join(process.resourcesPath, 'server', 'PrecutToolServer.exe');
      args = ['--config', runtimeConfigPath, command, ...options.args];
    } else {
      executable = 'py';
      args = ['-3.12', '-m', 'bf_highlight.cli', '--config', runtimeConfigPath, command, ...options.args];
      env.PYTHONPATH = path.join(cwd, 'src');
    }
    const processHandle = spawn(executable, args, { cwd, env, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
    let stdout = '';
    let stderr = '';
    processHandle.stdout.setEncoding('utf8').on('data', chunk => { stdout += chunk; });
    processHandle.stderr.setEncoding('utf8').on('data', chunk => { stderr += chunk; });
    processHandle.once('error', reject);
    processHandle.once('exit', (code, signal) => {
      if (code !== 0) {
        reject(new Error((stderr || stdout || `Maintenance process ended with ${signal || code}.`).trim()));
        return;
      }
      if (options.json) {
        try { resolve(JSON.parse(stdout.trim())); }
        catch { reject(new Error('The maintenance operation returned an invalid result.')); }
      } else resolve(stdout.trim());
    });
  });
}

async function checkBackendDatabaseHealth() {
  const response = await fetch(`${baseUrl}/api/diagnostics`, {
    headers: { Authorization: `Bearer ${authToken}` },
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error('The local service health check failed after database restore.');
  const health = await response.json();
  if (health.database_integrity !== 'ok') throw new Error('The restored database failed its integrity check.');
}

async function restoreDatabaseFromPath(sourcePath) {
  if (typeof sourcePath !== 'string' || !path.isAbsolute(sourcePath))
    throw new Error('Database backup path must be absolute.');
  const resolvedPath = path.resolve(sourcePath);
  const stat = await fs.promises.stat(resolvedPath);
  if (!stat.isFile() || stat.size < 16)
    throw new Error('Database backup must be a non-empty SQLite file.');
  const handle = await fs.promises.open(resolvedPath, 'r');
  let header;
  try {
    header = Buffer.alloc(16);
    await handle.read(header, 0, header.length, 0);
  } finally {
    await handle.close();
  }
  if (header.toString('binary') !== 'SQLite format 3\u0000')
    throw new Error('Selected file is not a SQLite database.');

  return coordinateDatabaseRestore(resolvedPath, {
    preflight: async () => {
      const response = await fetch(`${baseUrl}/api/system/restore-preflight`, {
        headers: { Authorization: `Bearer ${authToken}` },
        signal: AbortSignal.timeout(5000),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Could not check whether database restore is safe.');
      return result;
    },
    stopBackend: requestBackendShutdown,
    stopBackendAfterFailure: stopBackendAfterRestoreFailure,
    restore: async filePath => runMaintenanceCommand('restore-db', { args: ['--source', filePath], json: true }),
    startBackend: async () => {
      startBackend(runtimeConfigPath, activePort);
      await waitForBackend(`${baseUrl}/`);
    },
    checkBackendHealth: checkBackendDatabaseHealth,
    rollback: async result => {
      const args = ['--snapshot', result.snapshot_path];
      for (const sidecar of result.quarantined_sidecars || []) args.push('--sidecar', sidecar);
      const rollback = await runMaintenanceCommand('rollback-db', { args, json: true });
      return rollback.quarantined_sidecars || [];
    },
    finalize: async sidecars => {
      const args = sidecars.flatMap(sidecar => ['--sidecar', sidecar]);
      await runMaintenanceCommand('finalize-db-restore', { args, json: true });
    },
  });
}

async function restoreDatabaseFromDialog() {
  const sourcePath = await chooseDatabaseBackup(dialog, appWindow);
  if (!sourcePath) return { ok: false, cancelled: true };
  return restoreDatabaseFromPath(sourcePath);
}

function clearTemporaryCache() {
  if (!appWindow || appWindow.isDestroyed())
    return Promise.resolve({ cleared: [], failed: [], session_cleared: false });
  return clearChromiumCache(app.getPath('userData'), () => appWindow.webContents.session.clearCache());
}

async function revealLibraryItem(kind, recordId) {
  if (!['video', 'clip', 'render', 'project'].includes(kind) || !Number.isSafeInteger(recordId) || recordId <= 0)
    throw new Error('Invalid registered library item.');
  const { revealRegisteredItem } = require('./library-actions.cjs');
  return revealRegisteredItem({
    kind,
    id: recordId,
    exists: fs.existsSync,
    shell,
    resolvePath: async (itemKind, itemId) => {
      const response = await fetch(`${baseUrl}/api/desktop/items/${itemKind}/${itemId}/path`, {
        headers: { Authorization: `Bearer ${authToken}` },
        signal: AbortSignal.timeout(5000),
      });
      if (!response.ok) throw new Error('Registered file or folder is unavailable.');
      return (await response.json()).path;
    },
  });
}

  ipcMain.handle('precuttool:restore-database', async event => {
  if (!appWindow || event.sender !== appWindow.webContents) throw new Error('Restore is available only from the PrecutTool window.');
  return restoreDatabaseFromDialog();
  });

ipcMain.handle('precuttool:clear-temporary-cache', async event => {
  if (!appWindow || event.sender !== appWindow.webContents) throw new Error('Cache clearing is available only from the PrecutTool window.');
  const approval = await dialog.showMessageBox(appWindow, {
    type: 'warning', title: 'Clear temporary cache?',
    message: 'Previews and other cached data may need to be rebuilt.',
    detail: 'Only Chromium cache folders and the session cache will be cleared. Project data, backups, media, VEGAS files and settings will remain in place.',
    buttons: ['Clear cache', 'Cancel'], defaultId: 1, cancelId: 1,
  });
  if (approval.response !== 0) return { cancelled: true, cleared: [], failed: [] };
  return clearTemporaryCache();
});

function stopBackend() {
  if (backend && backend.exitCode === null) backend.kill();
  backend = null;
}

app.whenReady().then(start).catch(error => {
  console.error(error);
  dialog.showErrorBox('PrecutTool could not start safely', error.message);
  stopBackend();
  app.quit();
});
app.on('before-quit', event => {
  if (allowAppQuit) { stopBackend(); return; }
  event.preventDefault();
  persistClosingContext().then(() => {
    allowWindowClose = true;
    allowAppQuit = true;
    app.quit();
  });
});

ipcMain.handle('precuttool:reveal-library-item', async (event, kind, id) => {
  if (!appWindow || event.sender !== appWindow.webContents) throw new Error('Available only from the PrecutTool window.');
  return revealLibraryItem(kind, id);
});
app.on('will-quit', () => {
  const bridge = agentHostBridge;
  agentHostBridge = null;
  if (bridge) bridge.close().catch(error => console.error('Could not close the MCP host bridge:', error.message));
});
app.on('window-all-closed', () => app.quit());
