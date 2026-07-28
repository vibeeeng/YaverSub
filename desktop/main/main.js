const { app, BrowserWindow, ipcMain, shell, dialog, safeStorage } = require("electron");
const started = require("electron-squirrel-startup");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");
import { createGroqKeyStore } from "./groq-key-store.js";
import { createYtDlpToolManager } from "./ytdlp-tool-manager.js";

if (started) {
  app.quit();
}

let mainWindow = null;
let backendProcess = null;
let groqKeyStore = null;
let ytdlpToolManager = null;
let backendInfo = {
  apiBaseUrl: null,
  jobsDir: null,
  jobsDirSource: null,
  downloadsDir: null,
  downloadsDirSource: null,
  ytdlpPath: null,
  migratedJobs: 0,
  python: null,
  status: "starting",
  error: null
};

function projectRoot() {
  return app.isPackaged ? process.resourcesPath : app.getAppPath();
}

function executableExists(candidate) {
  return fs.existsSync(candidate) && fs.statSync(candidate).isFile();
}

function settingsPath() {
  return path.join(app.getPath("userData"), "settings.json");
}

function readSettings() {
  try {
    return JSON.parse(fs.readFileSync(settingsPath(), "utf-8"));
  } catch {
    return {};
  }
}

function writeSettings(settings) {
  const target = settingsPath();
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.writeFileSync(target, JSON.stringify(settings, null, 2), "utf-8");
}

function defaultJobsDir() {
  return path.join(app.getPath("documents"), "YaverSub", "jobs");
}

function defaultDownloadsDir() {
  return path.join(app.getPath("documents"), "YaverSub", "downloads");
}

function downloadStateDir() {
  return path.join(app.getPath("userData"), "downloads");
}

function resolveDownloadsDir() {
  if (process.env.YAVERSUB_DOWNLOADS_DIR) {
    return {
      downloadsDir: process.env.YAVERSUB_DOWNLOADS_DIR,
      source: "env"
    };
  }
  const settings = readSettings();
  if (
    typeof settings.downloadsDir === "string" &&
    settings.downloadsDir.trim()
  ) {
    return { downloadsDir: settings.downloadsDir, source: "settings" };
  }
  return { downloadsDir: defaultDownloadsDir(), source: "default" };
}

function legacyJobsDir() {
  return path.join(app.getPath("userData"), "jobs");
}

function uniqueDestinationPath(targetDir, basename) {
  let candidate = path.join(targetDir, basename);
  if (!fs.existsSync(candidate)) {
    return candidate;
  }
  const parsed = path.parse(basename);
  for (let index = 2; index < 1000; index += 1) {
    candidate = path.join(targetDir, `${parsed.name}-${index}${parsed.ext}`);
    if (!fs.existsSync(candidate)) {
      return candidate;
    }
  }
  throw new Error(`Unable to find a free destination for ${basename}.`);
}

function movePath(source, destination) {
  try {
    fs.renameSync(source, destination);
  } catch (error) {
    if (error.code !== "EXDEV") {
      throw error;
    }
    fs.cpSync(source, destination, { recursive: true });
    fs.rmSync(source, { recursive: true, force: true });
  }
}

function migrateLegacyJobsIfNeeded(jobsDir, source) {
  if (source !== "default") {
    return 0;
  }
  const legacyDir = legacyJobsDir();
  if (path.resolve(legacyDir) === path.resolve(jobsDir) || !fs.existsSync(legacyDir)) {
    return 0;
  }

  fs.mkdirSync(jobsDir, { recursive: true });
  const entries = fs.readdirSync(legacyDir, { withFileTypes: true });
  let moved = 0;
  for (const entry of entries) {
    const sourcePath = path.join(legacyDir, entry.name);
    const destinationPath = uniqueDestinationPath(jobsDir, entry.name);
    movePath(sourcePath, destinationPath);
    moved += 1;
  }

  try {
    fs.rmdirSync(legacyDir);
  } catch {
    // Non-empty legacy directory is left in place if a hidden or locked file remains.
  }
  return moved;
}

function resolveJobsDir() {
  if (process.env.JOBS_DIR) {
    return { jobsDir: process.env.JOBS_DIR, source: "env", migratedJobs: 0 };
  }
  const settings = readSettings();
  if (typeof settings.jobsDir === "string" && settings.jobsDir.trim()) {
    return { jobsDir: settings.jobsDir, source: "settings", migratedJobs: 0 };
  }
  const jobsDir = defaultJobsDir();
  return { jobsDir, source: "default", migratedJobs: migrateLegacyJobsIfNeeded(jobsDir, "default") };
}

function resolvePython() {
  const root = projectRoot();
  const override = process.env.YAVERSUB_PYTHON;
  if (override) {
    return override;
  }

  const venvPython = process.platform === "win32"
    ? path.join(root, ".venv", "Scripts", "python.exe")
    : path.join(root, ".venv", "bin", "python");
  if (executableExists(venvPython)) {
    return venvPython;
  }

  return process.platform === "win32" ? "python" : "python3";
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : null;
      server.close(() => {
        if (port) {
          resolve(port);
        } else {
          reject(new Error("Unable to allocate a backend port."));
        }
      });
    });
  });
}

async function waitForBackend(apiBaseUrl) {
  const deadline = Date.now() + 30000;
  let lastError = null;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${apiBaseUrl}/health`);
      if (response.ok) {
        return;
      }
      lastError = new Error(`Health check returned ${response.status}`);
    } catch (error) {
      lastError = error;
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw lastError || new Error("Backend health check timed out.");
}

async function startBackend() {
  const port = await getFreePort();
  const python = resolvePython();
  const jobsConfig = resolveJobsDir();
  const jobsDir = jobsConfig.jobsDir;
  const downloadsConfig = resolveDownloadsDir();
  const downloadsDir = downloadsConfig.downloadsDir;
  const downloadStateDir = path.join(app.getPath("userData"), "downloads");
  if (!ytdlpToolManager) {
    throw new Error("yt-dlp tool manager is not ready.");
  }
  const ytdlpStatus = await ytdlpToolManager.getStatus();
  const ytdlpPath = ytdlpStatus.executablePath || ytdlpToolManager.executablePath;
  if (!ytdlpPath) {
    throw new Error("yt-dlp tool manager is not ready.");
  }
  const apiBaseUrl = `http://127.0.0.1:${port}`;
  const args = ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(port)];
  const storedGroqApiKey = groqKeyStore?.getKey();
  const backendEnv = {
    ...process.env,
    JOBS_DIR: jobsDir,
    YAVERSUB_YTDLP_PATH: ytdlpPath,
    YAVERSUB_DOWNLOADS_DIR: downloadsDir,
    YAVERSUB_DOWNLOAD_STATE_DIR: downloadStateDir,
    PYTHONUNBUFFERED: "1"
  };
  if (storedGroqApiKey) {
    backendEnv.GROQ_API_KEY = storedGroqApiKey;
  }

  backendInfo = {
    apiBaseUrl,
    jobsDir,
    jobsDirSource: jobsConfig.source,
    downloadsDir,
    downloadsDirSource: downloadsConfig.source,
    ytdlpPath,
    migratedJobs: jobsConfig.migratedJobs,
    python,
    status: "starting",
    error: null
  };

  backendProcess = spawn(python, args, {
    cwd: projectRoot(),
    shell: false,
    env: backendEnv,
    stdio: ["ignore", "pipe", "pipe"]
  });

  backendProcess.stdout.on("data", (chunk) => {
    console.log(`[backend] ${chunk.toString().trim()}`);
  });
  backendProcess.stderr.on("data", (chunk) => {
    console.error(`[backend] ${chunk.toString().trim()}`);
  });
  backendProcess.once("exit", (code, signal) => {
    backendInfo = {
      ...backendInfo,
      status: "stopped",
      error: code === 0 || signal ? null : `Backend exited with code ${code}.`
    };
    backendProcess = null;
  });

  try {
    await waitForBackend(apiBaseUrl);
    backendInfo = { ...backendInfo, status: "running", error: null };
  } catch (error) {
    backendInfo = { ...backendInfo, status: "failed", error: error.message };
  }

  return backendInfo;
}

function stopBackend() {
  return new Promise((resolve) => {
    if (!backendProcess || backendProcess.killed) {
      resolve();
      return;
    }
    const processToStop = backendProcess;
    const timeout = setTimeout(() => {
      if (processToStop && !processToStop.killed) {
        processToStop.kill("SIGKILL");
      }
      resolve();
    }, 5000);
    processToStop.once("exit", () => {
      clearTimeout(timeout);
      resolve();
    });
    processToStop.kill();
  });
}

async function restartBackend() {
  await stopBackend();
  return startBackend();
}

async function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1360,
    height: 900,
    minWidth: 1100,
    minHeight: 720,
    title: "YaverSub",
    backgroundColor: "#f4f7fb",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      preload: path.join(__dirname, "preload.js")
    }
  });

  if (typeof MAIN_WINDOW_VITE_DEV_SERVER_URL !== "undefined" && MAIN_WINDOW_VITE_DEV_SERVER_URL) {
    await mainWindow.loadURL(MAIN_WINDOW_VITE_DEV_SERVER_URL);
  } else if (backendInfo.apiBaseUrl) {
    await mainWindow.loadURL(`${backendInfo.apiBaseUrl}/desktop`);
  } else {
    const rendererName = typeof MAIN_WINDOW_VITE_NAME !== "undefined" ? MAIN_WINDOW_VITE_NAME : "main_window";
    await mainWindow.loadFile(path.join(__dirname, `../renderer/${rendererName}/index.html`));
  }
}

function validateDownloadId(downloadId) {
  if (
    typeof downloadId !== "string" ||
    !/^download_[a-f0-9]{32}$/.test(downloadId)
  ) {
    throw new Error("Invalid download ID.");
  }
  return downloadId;
}

function pathIsInside(root, candidate) {
  const relative = path.relative(root, candidate);
  return relative !== "" && !relative.startsWith("..") && !path.isAbsolute(relative);
}

function resolveDownloadedFile(downloadId) {
  const validatedId = validateDownloadId(downloadId);
  const stateDir = downloadStateDir();
  const recordPath = path.join(stateDir, `${validatedId}.json`);
  if (!fs.existsSync(recordPath) || fs.statSync(recordPath).size > 1024 * 1024) {
    throw new Error("Download record was not found.");
  }
  let record;
  try {
    record = JSON.parse(fs.readFileSync(recordPath, "utf-8"));
  } catch {
    throw new Error("Download record is invalid.");
  }
  if (
    record.download_id !== validatedId ||
    record.status !== "completed" ||
    typeof record.output_path !== "string"
  ) {
    throw new Error("Download is not complete.");
  }

  const downloadsDir = backendInfo.downloadsDir;
  if (!downloadsDir) {
    throw new Error("Downloads directory is unavailable.");
  }
  fs.mkdirSync(downloadsDir, { recursive: true });
  if (!fs.existsSync(record.output_path) || !fs.statSync(record.output_path).isFile()) {
    throw new Error("Downloaded file was not found.");
  }
  const root = fs.realpathSync(downloadsDir);
  const candidate = fs.realpathSync(record.output_path);
  if (!pathIsInside(root, candidate)) {
    throw new Error("Downloaded file is outside the configured directory.");
  }
  return candidate;
}

ipcMain.handle("backend:info", () => backendInfo);
ipcMain.handle("ytdlp:status", () => {
  if (!ytdlpToolManager) {
    return {
      installed: false,
      version: null,
      latestVersion: null,
      updateAvailable: false,
      supported: false,
      busy: false,
      error: "tool_manager_unavailable"
    };
  }
  return ytdlpToolManager.getStatus();
});
ipcMain.handle("ytdlp:checkUpdate", (_event, force = false) => {
  if (!ytdlpToolManager) {
    throw new Error("yt-dlp tool manager is not ready.");
  }
  return ytdlpToolManager.checkForUpdate({ force: force === true });
});
ipcMain.handle("ytdlp:install", () => {
  if (!ytdlpToolManager) {
    throw new Error("yt-dlp tool manager is not ready.");
  }
  return ytdlpToolManager.install();
});
ipcMain.handle("ytdlp:update", () => {
  if (!ytdlpToolManager) {
    throw new Error("yt-dlp tool manager is not ready.");
  }
  return ytdlpToolManager.update();
});
ipcMain.handle("groq-key:status", () => groqKeyStore?.getStatus() || {
  stored: false,
  storageAvailable: false,
  storageBackend: null,
  storageError: "secure_storage_unavailable"
});
ipcMain.handle("groq-key:save", async (_event, apiKey) => {
  if (!groqKeyStore) {
    throw new Error("Secure storage is not ready.");
  }
  const groq = groqKeyStore.save(apiKey);
  const backend = await restartBackend();
  return { backend, groq };
});
ipcMain.handle("groq-key:remove", async () => {
  if (!groqKeyStore) {
    throw new Error("Secure storage is not ready.");
  }
  const groq = groqKeyStore.remove();
  const backend = await restartBackend();
  return { backend, groq };
});
ipcMain.handle("backend:selectJobsDir", async () => {
  if (process.env.JOBS_DIR) {
    return { ...backendInfo, cancelled: true, error: "JOBS_DIR environment override is active." };
  }
  const result = await dialog.showOpenDialog(mainWindow, {
    title: "Select output folder",
    defaultPath: backendInfo.jobsDir || defaultJobsDir(),
    properties: ["openDirectory", "createDirectory"]
  });
  if (result.canceled || !result.filePaths[0]) {
    return { ...backendInfo, cancelled: true };
  }
  writeSettings({ ...readSettings(), jobsDir: result.filePaths[0] });
  return restartBackend();
});
ipcMain.handle("backend:openJobsDir", async () => {
  if (!backendInfo.jobsDir) {
    return false;
  }
  fs.mkdirSync(backendInfo.jobsDir, { recursive: true });
  const error = await shell.openPath(backendInfo.jobsDir);
  return error || true;
});
ipcMain.handle("backend:selectDownloadsDir", async () => {
  if (process.env.YAVERSUB_DOWNLOADS_DIR) {
    return {
      ...backendInfo,
      cancelled: true,
      error: "YAVERSUB_DOWNLOADS_DIR environment override is active."
    };
  }
  const result = await dialog.showOpenDialog(mainWindow, {
    title: "Select download folder",
    defaultPath: backendInfo.downloadsDir || defaultDownloadsDir(),
    properties: ["openDirectory", "createDirectory"]
  });
  if (result.canceled || !result.filePaths[0]) {
    return { ...backendInfo, cancelled: true };
  }
  writeSettings({
    ...readSettings(),
    downloadsDir: result.filePaths[0]
  });
  return restartBackend();
});
ipcMain.handle("backend:openDownloadsDir", async () => {
  if (!backendInfo.downloadsDir) {
    return false;
  }
  fs.mkdirSync(backendInfo.downloadsDir, { recursive: true });
  const error = await shell.openPath(backendInfo.downloadsDir);
  return error || true;
});
ipcMain.handle("downloads:openFile", async (_event, downloadId) => {
  const target = resolveDownloadedFile(downloadId);
  const error = await shell.openPath(target);
  return error || true;
});
ipcMain.handle("downloads:showFile", (_event, downloadId) => {
  const target = resolveDownloadedFile(downloadId);
  shell.showItemInFolder(target);
  return true;
});
ipcMain.handle("app:openExternal", (_event, url) => {
  if (typeof url === "string" && url.startsWith("http://127.0.0.1:")) {
    return shell.openExternal(url);
  }
  return false;
});

app.whenReady().then(async () => {
  groqKeyStore = createGroqKeyStore({
    safeStorage,
    platform: process.platform,
    readSettings,
    writeSettings
  });
  ytdlpToolManager = createYtDlpToolManager({
    toolDir: path.join(app.getPath("userData"), "tools", "yt-dlp"),
    platform: process.platform,
    arch: process.arch,
    readSettings,
    writeSettings
  });
  await startBackend();
  await createWindow();

  app.on("activate", async () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      await createWindow();
    }
  });
});

app.on("before-quit", () => {
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill();
  }
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
