const { app, BrowserWindow, Menu, dialog, ipcMain, shell } = require('electron');
const { spawn, execFileSync } = require('child_process');
const fs = require('fs');
const http = require('http');
const https = require('https');
const net = require('net');
const path = require('path');

const CLOUD_URL = 'https://nila-edu.vercel.app';
const DEFAULT_LOCAL_URL = 'http://127.0.0.1:8000';

let mainWindow = null;
let backendProc = null;
let localBackendDir = null;
let activeUrl = CLOUD_URL;
let activeMode = 'cloud';
let isQuitting = false;

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });
}

function getUvicornPath(backendDir) {
  const candidates =
    process.platform === 'win32'
      ? [
          path.join(backendDir, '.venv', 'Scripts', 'uvicorn.exe'),
          path.join(backendDir, '.venv', 'Scripts', 'uvicorn'),
        ]
      : [path.join(backendDir, '.venv', 'bin', 'uvicorn')];
  return candidates.find((p) => fs.existsSync(p)) || null;
}

function findLocalBackendDir() {
  const candidates = [
    process.env.NILAEDU_BACKEND_DIR,
    path.resolve(__dirname, '..', 'backend'),
    path.resolve(path.dirname(process.execPath), 'backend'),
    path.resolve(path.dirname(process.execPath), '..', '..', 'backend'),
    path.resolve('f:\\Nila\\NILA.edu\\backend'),
  ].filter(Boolean);

  for (const dir of candidates) {
    if (fs.existsSync(path.join(dir, 'app', 'main.py')) && getUvicornPath(dir)) {
      return dir;
    }
  }
  return null;
}

function checkHealth(baseUrl, timeoutMs = 2000) {
  return new Promise((resolve) => {
    let target;
    try {
      target = new URL('/api/health', baseUrl);
    } catch {
      resolve(null);
      return;
    }
    const client = target.protocol === 'https:' ? https : http;
    const req = client.get(
      target,
      { timeout: timeoutMs },
      (res) => {
        if (res.statusCode && res.statusCode >= 400) {
          res.resume();
          resolve(null);
          return;
        }
        let body = '';
        res.setEncoding('utf8');
        res.on('data', (chunk) => {
          body += chunk;
        });
        res.on('end', () => {
          try {
            const parsed = JSON.parse(body);
            resolve(parsed && typeof parsed === 'object' ? parsed : null);
          } catch {
            resolve(null);
          }
        });
      },
    );
    req.on('timeout', () => {
      req.destroy();
      resolve(null);
    });
    req.on('error', () => {
      resolve(null);
    });
  });
}

function getAvailablePort(preferredPort = 8000) {
  return new Promise((resolve) => {
    const tester = net.createServer();
    tester.once('error', () => {
      const fallback = net.createServer();
      fallback.once('error', () => resolve(preferredPort));
      fallback.listen(0, '127.0.0.1', () => {
        const addr = fallback.address();
        const port = typeof addr === 'object' && addr ? addr.port : preferredPort;
        fallback.close(() => resolve(port));
      });
    });
    tester.listen(preferredPort, '127.0.0.1', () => {
      tester.close(() => resolve(preferredPort));
    });
  });
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function stopSpawnedBackend() {
  if (!backendProc || backendProc.killed) {
    backendProc = null;
    return;
  }
  const pid = backendProc.pid;
  backendProc = null;
  if (!pid) return;
  try {
    if (process.platform === 'win32') {
      execFileSync('taskkill', ['/pid', String(pid), '/T', '/F'], {
        stdio: 'ignore',
        windowsHide: true,
      });
    } else {
      process.kill(pid, 'SIGTERM');
    }
  } catch {
    // Process may already have exited
  }
}

async function startLocalBackend() {
  const running = await checkHealth(DEFAULT_LOCAL_URL, 1500);
  if (running && running.service === 'NILA.edu') {
    localBackendDir = findLocalBackendDir();
    return DEFAULT_LOCAL_URL;
  }

  const backendDir = findLocalBackendDir();
  if (!backendDir) return null;
  const uvicornPath = getUvicornPath(backendDir);
  if (!uvicornPath) return null;

  localBackendDir = backendDir;
  stopSpawnedBackend();

  const port = await getAvailablePort(8000);
  const url = `http://127.0.0.1:${port}`;
  backendProc = spawn(
    uvicornPath,
    [
      'app.main:create_app',
      '--factory',
      '--app-dir',
      backendDir,
      '--host',
      '127.0.0.1',
      '--port',
      String(port),
    ],
    {
      cwd: backendDir,
      env: { ...process.env, HF_HUB_OFFLINE: '1' },
      windowsHide: true,
      stdio: 'ignore',
    },
  );
  backendProc.on('exit', () => {
    backendProc = null;
  });

  const deadline = Date.now() + 12000;
  while (Date.now() < deadline) {
    if (!backendProc) break;
    const health = await checkHealth(url, 800);
    if (health && health.service === 'NILA.edu') {
      return url;
    }
    await sleep(300);
  }

  stopSpawnedBackend();
  return null;
}

async function resolveAndLoadBackend(preferredMode = 'auto') {
  if (!mainWindow || mainWindow.isDestroyed()) return { mode: activeMode, url: activeUrl };

  if (preferredMode === 'cloud') {
    activeUrl = CLOUD_URL;
    activeMode = 'cloud';
    await mainWindow.loadURL(CLOUD_URL);
    return { mode: activeMode, url: activeUrl };
  }

  const localUrl = await startLocalBackend();
  if (localUrl) {
    activeUrl = localUrl;
    activeMode = 'local';
    await mainWindow.loadURL(localUrl);
    return { mode: activeMode, url: activeUrl };
  }

  if (preferredMode === 'local') {
    dialog.showMessageBox(mainWindow, {
      type: 'warning',
      title: 'NILA.edu Local Engine Unavailable',
      message: 'Could not start or connect to the local NILA.edu backend.',
      detail:
        'Ensure backend/.venv exists with uvicorn installed, or switch to Cloud App (nila-edu.vercel.app). Falling back to Cloud App.',
    });
  }

  activeUrl = CLOUD_URL;
  activeMode = 'cloud';
  await mainWindow.loadURL(CLOUD_URL);
  return { mode: activeMode, url: activeUrl };
}

function buildAppMenu() {
  const template = [
    {
      label: 'NILA.edu',
      submenu: [
        { role: 'reload' },
        { role: 'forceReload' },
        { type: 'separator' },
        { role: 'quit' },
      ],
    },
    {
      label: 'Edit',
      submenu: [
        { role: 'undo' },
        { role: 'redo' },
        { type: 'separator' },
        { role: 'cut' },
        { role: 'copy' },
        { role: 'paste' },
        { role: 'selectAll' },
      ],
    },
    {
      label: 'View',
      submenu: [
        { role: 'resetZoom' },
        { role: 'zoomIn' },
        { role: 'zoomOut' },
        { type: 'separator' },
        { role: 'togglefullscreen' },
        { role: 'toggleDevTools' },
      ],
    },
    {
      label: 'Backend',
      submenu: [
        {
          label: 'Local Engine (ManimGL + Kokoro + Gemini)',
          click: () => resolveAndLoadBackend('local'),
        },
        {
          label: 'Cloud App (nila-edu.vercel.app)',
          click: () => resolveAndLoadBackend('cloud'),
        },
        { type: 'separator' },
        {
          label: 'Connection Status…',
          click: async () => {
            const health = await checkHealth(activeUrl, 3000);
            const lines = [
              `Active Mode: ${activeMode}`,
              `URL: ${activeUrl}`,
              `TTS Engine: ${health?.tts_engine || 'unknown'}`,
              `Gemini Configured: ${health ? String(Boolean(health.gemini_configured)) : 'unknown'}`,
              `Gemini Model: ${health?.gemini_model || 'unknown'}`,
            ];
            dialog.showMessageBox(mainWindow, {
              type: 'info',
              title: 'NILA.edu Connection Status',
              message: health ? 'Connected to NILA.edu' : 'Status Check Unreachable',
              detail: lines.join('\n'),
            });
          },
        },
        {
          label: 'Open Data Folder',
          click: async () => {
            const dir = localBackendDir || findLocalBackendDir();
            const dataDir = dir ? path.join(dir, 'data') : null;
            if (dataDir && fs.existsSync(dataDir)) {
              await shell.openPath(dataDir);
            } else {
              dialog.showMessageBox(mainWindow, {
                type: 'info',
                title: 'NILA.edu Data Folder',
                message: 'Local data folder not found on this machine.',
              });
            }
          },
        },
      ],
    },
    {
      label: 'Help',
      submenu: [
        {
          label: 'Open NILA.edu Cloud in Browser',
          click: () => shell.openExternal(CLOUD_URL),
        },
        {
          label: 'About NILA.edu',
          click: () =>
            dialog.showMessageBox(mainWindow, {
              type: 'info',
              title: 'About NILA.edu',
              message: 'NILA.edu Desktop',
              detail:
                'Adaptive Learning & ManimGL Narrated Explainer Studio (Hack the Vibe 2026).',
            }),
        },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function isSameOriginUrl(urlStr) {
  try {
    const parsed = new URL(urlStr);
    const active = new URL(activeUrl);
    const cloud = new URL(CLOUD_URL);
    return parsed.origin === active.origin || parsed.origin === cloud.origin;
  } catch {
    return false;
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1360,
    height: 860,
    minWidth: 980,
    minHeight: 640,
    backgroundColor: '#212121',
    title: 'NILA.edu',
    icon: path.join(__dirname, 'assets', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (!isSameOriginUrl(url)) {
      shell.openExternal(url);
    }
    return { action: 'deny' };
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  mainWindow.loadFile(path.join(__dirname, 'splash.html'));
  resolveAndLoadBackend('auto');
}

ipcMain.handle('nila:status', async () => {
  const health = await checkHealth(activeUrl, 2500);
  return {
    mode: activeMode,
    url: activeUrl,
    localAvailable: Boolean(findLocalBackendDir()),
    health,
  };
});

ipcMain.handle('nila:switch', async (_event, mode) => {
  const targetMode = mode === 'local' || mode === 'cloud' ? mode : 'auto';
  return resolveAndLoadBackend(targetMode);
});

app.whenReady().then(() => {
  buildAppMenu();
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('before-quit', () => {
  isQuitting = true;
  stopSpawnedBackend();
});

app.on('window-all-closed', () => {
  if (!isQuitting) stopSpawnedBackend();
  if (process.platform !== 'darwin') app.quit();
});
