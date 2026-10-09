const { app, BrowserWindow, session, shell } = require('electron');
const { spawn } = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');
const yaml = require('yaml');

let backend = null;
let authToken = null;
let appWindow = null;
let baseUrl = null;

function listenPort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const port = server.address().port;
      server.close(() => resolve(port));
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
  const examplePath = app.isPackaged
    ? path.join(process.resourcesPath, 'pipeline.example.yaml')
    : path.join(app.getAppPath(), 'config', 'pipeline.example.yaml');
  if (!fs.existsSync(userConfigPath)) fs.copyFileSync(examplePath, userConfigPath);
  const config = yaml.parse(fs.readFileSync(userConfigPath, 'utf8')) || {};
  config.paths = config.paths || {};
  config.paths.database = path.join(dataDir, 'precuttool.sqlite');
  config.paths.export_json = path.join(dataDir, 'highlights.json');
  config.paths.vegas_json = path.join(dataDir, 'vegas_approved_highlights.json');
  config.paths.sources = config.paths.sources || [];
  config.review = { ...(config.review || {}), host: '127.0.0.1', port };
  const runtimeConfig = path.join(configDir, 'runtime.yaml');
  fs.writeFileSync(runtimeConfig, yaml.stringify(config), 'utf8');
  return { runtimeConfig, appData, port };
}

function startBackend(runtimeConfig, port) {
  authToken = crypto.randomBytes(32).toString('hex');
  const env = { ...process.env, PRECUTTOOL_AUTH_TOKEN: authToken, PRECUTTOOL_PORT: String(port) };
  if (app.isPackaged) {
    const executable = path.join(process.resourcesPath, 'server', 'PrecutToolServer.exe');
    backend = spawn(executable, ['--config', runtimeConfig, 'review'], { env, windowsHide: true, stdio: 'ignore' });
  } else {
    const cwd = app.getAppPath();
    env.PYTHONPATH = path.join(cwd, 'src');
    backend = spawn('py', ['-3.12', '-m', 'bf_highlight.cli', '--config', runtimeConfig, 'review'], { cwd, env, windowsHide: true, stdio: 'ignore' });
  }
  backend.on('error', error => console.error('PrecutTool backend failed to start:', error.message));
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
  appWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 960,
    minHeight: 640,
    show: false,
    title: 'PrecutTool',
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
    },
  });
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
  appWindow.on('closed', () => { appWindow = null; });
  appWindow.loadURL(baseUrl);
}

async function start() {
  const port = await listenPort();
  baseUrl = `http://127.0.0.1:${port}`;
  const { runtimeConfig } = await prepareConfig(port);
  startBackend(runtimeConfig, port);
  await waitForBackend(`${baseUrl}/`);
  createWindow();
}

function stopBackend() {
  if (backend && backend.exitCode === null) backend.kill();
  backend = null;
}

app.whenReady().then(start).catch(error => {
  console.error(error);
  stopBackend();
  app.quit();
});
app.on('before-quit', stopBackend);
app.on('window-all-closed', () => app.quit());
