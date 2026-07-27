const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");

const {
  assetName,
  createYtDlpToolManager,
  findExecutableOnPath
} = require("./ytdlp-tool-manager");

function sha256(value) {
  return crypto.createHash("sha256").update(value).digest("hex");
}

function createHarness({
  installed = null,
  installedVersion = "2026.07.04",
  system = null,
  systemVersion = "2026.07.04",
  systemUsable = true,
  latestVersion = "2026.08.01",
  releaseBytes = "new-binary",
  checksum = null,
  now = Date.UTC(2026, 6, 24)
} = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "yaversub-ytdlp-"));
  const toolDir = path.join(root, "tools");
  fs.mkdirSync(toolDir, { recursive: true });
  const executablePath = path.join(toolDir, "yt-dlp.exe");
  if (installed !== null) {
    fs.writeFileSync(executablePath, installed);
  }
  const systemDir = path.join(root, "system");
  const systemPath = path.join(systemDir, "yt-dlp.exe");
  if (system !== null) {
    fs.mkdirSync(systemDir, { recursive: true });
    fs.writeFileSync(systemPath, system);
  }

  let settings = {};
  let releaseFetches = 0;
  const asset = "yt-dlp.exe";
  const releaseUrl = `https://github.com/yt-dlp/yt-dlp/releases/download/${latestVersion}`;
  const expectedChecksum = checksum ?? sha256(Buffer.from(releaseBytes));
  const fetchImpl = async (url) => {
    if (url === "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest") {
      releaseFetches += 1;
      return {
        ok: true,
        json: async () => ({
          tag_name: latestVersion,
          assets: [
            {
              name: asset,
              browser_download_url: `${releaseUrl}/${asset}`
            },
            {
              name: "SHA2-256SUMS",
              browser_download_url: `${releaseUrl}/SHA2-256SUMS`
            }
          ]
        })
      };
    }
    if (url.endsWith("/SHA2-256SUMS")) {
      return {
        ok: true,
        text: async () => `${expectedChecksum}  ${asset}\n`
      };
    }
    if (url.endsWith(`/${asset}`)) {
      return {
        ok: true,
        arrayBuffer: async () => Buffer.from(releaseBytes)
      };
    }
    throw new Error(`Unexpected URL: ${url}`);
  };

  const readVersion = async (candidate) => {
    if (candidate === systemPath) {
      if (!systemUsable) {
        throw new Error("system yt-dlp is unusable");
      }
      return systemVersion;
    }
    const bytes = fs.readFileSync(candidate, "utf-8");
    return bytes === releaseBytes ? latestVersion : installedVersion;
  };
  const manager = createYtDlpToolManager({
    toolDir,
    platform: "win32",
    arch: "x64",
    fetchImpl,
    now: () => now,
    readSettings: () => ({ ...settings }),
    writeSettings: (next) => {
      settings = { ...next };
    },
    findSystemExecutable: () => (system === null ? null : systemPath),
    readVersion
  });

  return {
    executablePath,
    fetchCalls: () => releaseFetches,
    getSettings: () => settings,
    manager,
    readInstalled: () => fs.readFileSync(executablePath, "utf-8"),
    readSystem: () => fs.readFileSync(systemPath, "utf-8"),
    remove: () => fs.rmSync(root, { recursive: true, force: true }),
    systemPath
  };
}

test("selects only supported official assets", () => {
  assert.equal(assetName("win32", "x64"), "yt-dlp.exe");
  assert.equal(assetName("darwin", "arm64"), "yt-dlp_macos");
  assert.equal(assetName("linux", "x64"), "yt-dlp_linux");
  assert.equal(assetName("linux", "arm64"), "yt-dlp_linux_aarch64");
  assert.throws(() => assetName("win32", "arm64"), /unsupported/i);
});

test("resolves a Windows yt-dlp executable from PATH", (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "yaversub-system-ytdlp-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const executablePath = path.join(root, "yt-dlp.exe");
  fs.writeFileSync(executablePath, "system-binary");

  const resolved = findExecutableOnPath({
    platform: "win32",
    env: { PATH: root },
    fsImpl: fs
  });

  assert.equal(resolved, fs.realpathSync(executablePath));
});

test("uses a valid system yt-dlp when the managed binary is absent", async (t) => {
  const harness = createHarness({ system: "system-binary" });
  t.after(harness.remove);

  const status = await harness.manager.getStatus();

  assert.equal(status.installed, true);
  assert.equal(status.version, "2026.07.04");
  assert.equal(status.source, "system");
  assert.equal(status.executablePath, harness.systemPath);
});

test("prefers the managed yt-dlp over a system binary", async (t) => {
  const harness = createHarness({
    installed: "managed-binary",
    system: "system-binary"
  });
  t.after(harness.remove);

  const status = await harness.manager.getStatus();

  assert.equal(status.source, "managed");
  assert.equal(status.executablePath, harness.executablePath);
});

test("does not use a system yt-dlp that fails version validation", async (t) => {
  const harness = createHarness({
    system: "broken-system-binary",
    systemUsable: false
  });
  t.after(harness.remove);

  const status = await harness.manager.getStatus();

  assert.equal(status.installed, false);
  assert.equal(status.version, null);
  assert.equal(status.source, null);
  assert.equal(status.executablePath, null);
  assert.equal(status.error, "binary_unusable");
});

test("installing a managed yt-dlp never changes the system binary", async (t) => {
  const harness = createHarness({ system: "system-binary" });
  t.after(harness.remove);

  const status = await harness.manager.install();

  assert.equal(status.source, "managed");
  assert.equal(harness.readSystem(), "system-binary");
  assert.equal(harness.readInstalled(), "new-binary");
});

test("rejects checksum mismatch and preserves current binary", async (t) => {
  const harness = createHarness({
    installed: "old-binary",
    releaseBytes: "new-binary",
    checksum: "0".repeat(64)
  });
  t.after(harness.remove);

  await assert.rejects(harness.manager.update(), /checksum/i);

  assert.equal(harness.readInstalled(), "old-binary");
});

test("caches update checks for 24 hours unless forced", async (t) => {
  const harness = createHarness({
    installed: "old-binary",
    installedVersion: "2026.07.04",
    latestVersion: "2026.08.01"
  });
  t.after(harness.remove);

  const first = await harness.manager.checkForUpdate({ force: false });
  const cached = await harness.manager.checkForUpdate({ force: false });

  assert.equal(first.updateAvailable, true);
  assert.equal(cached.latestVersion, "2026.08.01");
  assert.equal(harness.fetchCalls(), 1);
  await harness.manager.checkForUpdate({ force: true });
  assert.equal(harness.fetchCalls(), 2);
  assert.equal(
    harness.getSettings().lastYtDlpCheckAt,
    "2026-07-24T00:00:00.000Z"
  );
});

test("installs a verified stable binary and reports its version", async (t) => {
  const harness = createHarness();
  t.after(harness.remove);

  const status = await harness.manager.install();

  assert.equal(status.installed, true);
  assert.equal(status.version, "2026.08.01");
  assert.equal(status.updateAvailable, false);
  assert.equal(status.busy, false);
  assert.equal(harness.readInstalled(), "new-binary");
});

test("rejects non-stable release tags before downloading assets", async (t) => {
  const harness = createHarness({ latestVersion: "2026.08.01-nightly" });
  t.after(harness.remove);

  const status = await harness.manager.checkForUpdate({ force: true });

  assert.equal(status.error, "invalid_release");
  assert.equal(status.installed, false);
});
