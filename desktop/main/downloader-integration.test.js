const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");

const mainSource = fs.readFileSync(
  "desktop/main/main.js",
  "utf-8"
);
const preloadSource = fs.readFileSync(
  "desktop/preload/preload.js",
  "utf-8"
);
const rendererConfig = fs.readFileSync(
  "vite.renderer.config.mjs",
  "utf-8"
);

test("passes the validated selected yt-dlp path to the backend", () => {
  assert.match(
    mainSource,
    /const ytdlpStatus = await ytdlpToolManager\.getStatus\(\)/
  );
  assert.match(
    mainSource,
    /const ytdlpPath = ytdlpStatus\.executablePath \|\| ytdlpToolManager\.executablePath/
  );
  assert.match(mainSource, /YAVERSUB_YTDLP_PATH:\s*ytdlpPath/);
  assert.match(mainSource, /YAVERSUB_DOWNLOADS_DIR:\s*downloadsDir/);
  assert.match(
    mainSource,
    /YAVERSUB_DOWNLOAD_STATE_DIR:\s*downloadStateDir/
  );
  assert.match(mainSource, /shell:\s*false/);
  assert.match(
    mainSource,
    /app\.getPath\("documents"\),\s*"YaverSub",\s*"downloads"/
  );
});

test("exposes only narrow downloader IPC operations", () => {
  const methods = [
    "getYtDlpStatus",
    "checkYtDlpUpdate",
    "installYtDlp",
    "updateYtDlp",
    "selectDownloadsDir",
    "openDownloadsDir",
    "openDownloadedFile",
    "showDownloadedFile"
  ];
  for (const method of methods) {
    assert.match(preloadSource, new RegExp(`${method}:`));
  }
  assert.doesNotMatch(preloadSource, /executeYtDlp|runCommand|outputPath/);
  assert.match(mainSource, /function resolveDownloadedFile\(downloadId\)/);
  assert.match(mainSource, /validateDownloadId\(downloadId\)/);
  assert.doesNotMatch(mainSource, /openDownloadedFile.*outputPath/);
});

test("proxies downloader API calls only to the loopback backend", () => {
  assert.match(
    rendererConfig,
    /"\/downloads":\s*\{\s*target:\s*backendTarget,\s*changeOrigin:\s*true/s
  );
});
