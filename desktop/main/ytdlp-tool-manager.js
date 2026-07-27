const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { spawn } = require("node:child_process");

const RELEASE_API_URL =
  "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest";
const CHECKSUM_ASSET = "SHA2-256SUMS";
const UPDATE_CACHE_MS = 24 * 60 * 60 * 1000;
const STABLE_VERSION_PATTERN = /^\d{4}\.\d{2}\.\d{2}$/;

function assetName(platform, arch) {
  const assets = {
    "win32:x64": "yt-dlp.exe",
    "darwin:x64": "yt-dlp_macos",
    "darwin:arm64": "yt-dlp_macos",
    "linux:x64": "yt-dlp_linux",
    "linux:arm64": "yt-dlp_linux_aarch64"
  };
  const selected = assets[`${platform}:${arch}`];
  if (!selected) {
    throw toolError(
      "unsupported_platform",
      `Unsupported yt-dlp platform: ${platform}/${arch}`
    );
  }
  return selected;
}

function toolError(code, message) {
  const error = new Error(message);
  error.code = code;
  return error;
}

function isNewerVersion(candidate, installed) {
  if (!candidate || !installed) {
    return Boolean(candidate);
  }
  return candidate.localeCompare(installed) > 0;
}

function findExecutableOnPath({
  platform = process.platform,
  env = process.env,
  fsImpl = fs
} = {}) {
  const pathEntry = Object.entries(env || {}).find(
    ([key]) => key.toLowerCase() === "path"
  );
  const searchPath = pathEntry ? pathEntry[1] : "";
  if (typeof searchPath !== "string" || !searchPath) {
    return null;
  }
  const executableNames =
    platform === "win32" ? ["yt-dlp.exe"] : ["yt-dlp"];
  for (const rawDirectory of searchPath.split(path.delimiter)) {
    const directory = rawDirectory.trim().replace(/^"(.*)"$/, "$1");
    if (!directory) {
      continue;
    }
    for (const executableName of executableNames) {
      const candidate = path.join(directory, executableName);
      try {
        if (fsImpl.statSync(candidate).isFile()) {
          return fsImpl.realpathSync(candidate);
        }
      } catch {
        // Missing or inaccessible PATH entries are ignored.
      }
    }
  }
  return null;
}

function officialReleaseAssetUrl(value, version, name) {
  let parsed;
  try {
    parsed = new URL(value);
  } catch {
    throw toolError("invalid_release", "Official release asset URL is invalid.");
  }
  const expectedPath = `/yt-dlp/yt-dlp/releases/download/${version}/${name}`;
  if (
    parsed.protocol !== "https:" ||
    parsed.hostname !== "github.com" ||
    parsed.pathname !== expectedPath ||
    parsed.search ||
    parsed.hash
  ) {
    throw toolError(
      "invalid_release",
      "Release assets must come from the official yt-dlp repository."
    );
  }
  return parsed.toString();
}

async function readExecutableVersion(executablePath) {
  return new Promise((resolve, reject) => {
    const child = spawn(executablePath, ["--version"], {
      shell: false,
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
      timeout: 10000
    });
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (chunk) => {
      stdout = `${stdout}${chunk}`.slice(-1000);
    });
    child.stderr.on("data", (chunk) => {
      stderr = `${stderr}${chunk}`.slice(-1000);
    });
    child.once("error", reject);
    child.once("close", (code) => {
      if (code !== 0) {
        reject(
          toolError(
            "binary_verification_failed",
            `yt-dlp version check failed: ${stderr.trim() || code}`
          )
        );
        return;
      }
      const version = stdout.trim().split(/\r?\n/).at(-1);
      if (!STABLE_VERSION_PATTERN.test(version || "")) {
        reject(
          toolError(
            "binary_verification_failed",
            "yt-dlp returned an invalid stable version."
          )
        );
        return;
      }
      resolve(version);
    });
  });
}

function createYtDlpToolManager({
  toolDir,
  platform = process.platform,
  arch = process.arch,
  fetchImpl = globalThis.fetch,
  fsImpl = fs,
  now = () => Date.now(),
  readSettings,
  writeSettings,
  findSystemExecutable = () =>
    findExecutableOnPath({ platform, env: process.env, fsImpl }),
  readVersion = readExecutableVersion
}) {
  if (!toolDir || typeof readSettings !== "function" || typeof writeSettings !== "function") {
    throw new Error("yt-dlp tool manager requires a tool directory and settings access.");
  }

  let selectedAsset = null;
  let supported = true;
  try {
    selectedAsset = assetName(platform, arch);
  } catch {
    supported = false;
  }
  const executablePath = selectedAsset
    ? path.join(toolDir, selectedAsset)
    : path.join(toolDir, "yt-dlp-unsupported");
  let busy = false;
  let errorCode = supported ? null : "unsupported_platform";

  function exists(candidate) {
    return fsImpl.existsSync(candidate);
  }

  function removeIfPresent(candidate) {
    if (exists(candidate)) {
      fsImpl.unlinkSync(candidate);
    }
  }

  async function installedVersion() {
    if (!exists(executablePath)) {
      return null;
    }
    try {
      return await readVersion(executablePath);
    } catch {
      if (!errorCode) {
        errorCode = "binary_unusable";
      }
      return null;
    }
  }

  async function getStatus() {
    const settings = readSettings();
    let installed = exists(executablePath);
    let version = installed ? await installedVersion() : null;
    let source = installed ? "managed" : null;
    let selectedExecutablePath = installed ? executablePath : null;
    if (!installed && supported) {
      let systemExecutablePath = null;
      try {
        systemExecutablePath = findSystemExecutable();
      } catch {
        systemExecutablePath = null;
      }
      if (systemExecutablePath && exists(systemExecutablePath)) {
        try {
          version = await readVersion(systemExecutablePath);
          installed = true;
          source = "system";
          selectedExecutablePath = systemExecutablePath;
          if (errorCode === "binary_unusable") {
            errorCode = null;
          }
        } catch {
          errorCode = "binary_unusable";
        }
      }
    }
    const latestVersion =
      typeof settings.latestYtDlpVersion === "string"
        ? settings.latestYtDlpVersion
        : null;
    return {
      installed,
      version,
      source,
      executablePath: selectedExecutablePath,
      latestVersion,
      updateAvailable:
        Boolean(version) &&
        Boolean(latestVersion) &&
        isNewerVersion(latestVersion, version),
      supported,
      busy,
      error: errorCode
    };
  }

  async function fetchResponse(url, responseType) {
    if (typeof fetchImpl !== "function") {
      throw toolError("network_error", "Network access is unavailable.");
    }
    const response = await fetchImpl(url, {
      headers: {
        Accept:
          responseType === "json"
            ? "application/vnd.github+json"
            : "application/octet-stream"
      }
    });
    if (!response || !response.ok) {
      throw toolError(
        "network_error",
        "The official yt-dlp release could not be fetched."
      );
    }
    return response;
  }

  async function fetchLatestRelease() {
    const response = await fetchResponse(RELEASE_API_URL, "json");
    const payload = await response.json();
    const version = payload && payload.tag_name;
    if (!STABLE_VERSION_PATTERN.test(version || "")) {
      throw toolError(
        "invalid_release",
        "The latest yt-dlp release is not a stable date-tagged release."
      );
    }
    if (!Array.isArray(payload.assets)) {
      throw toolError("invalid_release", "The yt-dlp release has no assets.");
    }
    const binary = payload.assets.find((item) => item && item.name === selectedAsset);
    const checksums = payload.assets.find(
      (item) => item && item.name === CHECKSUM_ASSET
    );
    if (!binary || !checksums) {
      throw toolError(
        "invalid_release",
        "The yt-dlp release is missing a required official asset."
      );
    }
    return {
      version,
      binaryUrl: officialReleaseAssetUrl(
        binary.browser_download_url,
        version,
        selectedAsset
      ),
      checksumUrl: officialReleaseAssetUrl(
        checksums.browser_download_url,
        version,
        CHECKSUM_ASSET
      )
    };
  }

  function persistReleaseCheck(version) {
    writeSettings({
      ...readSettings(),
      lastYtDlpCheckAt: new Date(now()).toISOString(),
      latestYtDlpVersion: version
    });
  }

  async function checkForUpdate({ force = false } = {}) {
    if (!supported) {
      return getStatus();
    }
    if (busy) {
      throw toolError("busy", "A yt-dlp operation is already running.");
    }
    const settings = readSettings();
    const checkedAt = Date.parse(settings.lastYtDlpCheckAt || "");
    if (
      !force &&
      Number.isFinite(checkedAt) &&
      now() - checkedAt >= 0 &&
      now() - checkedAt < UPDATE_CACHE_MS
    ) {
      return getStatus();
    }

    busy = true;
    errorCode = null;
    try {
      const release = await fetchLatestRelease();
      persistReleaseCheck(release.version);
    } catch (error) {
      errorCode = error.code || "update_check_failed";
    } finally {
      busy = false;
    }
    return getStatus();
  }

  function parseChecksum(text) {
    const lines = String(text).split(/\r?\n/);
    for (const line of lines) {
      const match = line.match(/^([a-fA-F0-9]{64})\s+\*?(.+)$/);
      if (match && match[2] === selectedAsset) {
        return match[1].toLowerCase();
      }
    }
    throw toolError(
      "checksum_missing",
      `Checksum for ${selectedAsset} is missing.`
    );
  }

  function replaceExecutable(stagedPath, expectedVersion) {
    const oldPath = `${executablePath}.old`;
    const hadCurrent = exists(executablePath);
    let movedCurrent = false;
    let installedNew = false;
    try {
      if (exists(oldPath)) {
        removeIfPresent(oldPath);
      }
      if (hadCurrent) {
        fsImpl.renameSync(executablePath, oldPath);
        movedCurrent = true;
      }
      fsImpl.renameSync(stagedPath, executablePath);
      installedNew = true;
    } catch (error) {
      if (!exists(executablePath) && movedCurrent && exists(oldPath)) {
        fsImpl.renameSync(oldPath, executablePath);
      }
      throw error;
    }
    return async () => {
      try {
        const installed = await readVersion(executablePath);
        if (installed !== expectedVersion) {
          throw toolError(
            "binary_verification_failed",
            "Installed yt-dlp version does not match the release."
          );
        }
        if (movedCurrent) {
          removeIfPresent(oldPath);
        }
      } catch (error) {
        if (installedNew && exists(executablePath)) {
          removeIfPresent(executablePath);
        }
        if (movedCurrent && exists(oldPath)) {
          fsImpl.renameSync(oldPath, executablePath);
        }
        throw error;
      }
    };
  }

  async function installRelease() {
    if (!supported) {
      throw toolError(
        "unsupported_platform",
        `Unsupported yt-dlp platform: ${platform}/${arch}`
      );
    }
    if (busy) {
      throw toolError("busy", "A yt-dlp operation is already running.");
    }

    busy = true;
    errorCode = null;
    const stagedPath = `${executablePath}.new`;
    try {
      const release = await fetchLatestRelease();
      const checksumResponse = await fetchResponse(
        release.checksumUrl,
        "text"
      );
      const expectedChecksum = parseChecksum(await checksumResponse.text());
      const binaryResponse = await fetchResponse(
        release.binaryUrl,
        "arrayBuffer"
      );
      const bytes = Buffer.from(await binaryResponse.arrayBuffer());
      const actualChecksum = crypto
        .createHash("sha256")
        .update(bytes)
        .digest("hex");
      if (actualChecksum !== expectedChecksum) {
        throw toolError(
          "checksum_mismatch",
          "yt-dlp checksum verification failed."
        );
      }

      fsImpl.mkdirSync(toolDir, { recursive: true });
      removeIfPresent(stagedPath);
      fsImpl.writeFileSync(stagedPath, bytes, { mode: 0o755 });
      if (platform !== "win32") {
        fsImpl.chmodSync(stagedPath, 0o755);
      }
      const stagedVersion = await readVersion(stagedPath);
      if (stagedVersion !== release.version) {
        throw toolError(
          "binary_verification_failed",
          "Downloaded yt-dlp version does not match the release."
        );
      }
      const verifyInstalled = replaceExecutable(stagedPath, release.version);
      await verifyInstalled();
      persistReleaseCheck(release.version);
    } catch (error) {
      errorCode = error.code || "install_failed";
      removeIfPresent(stagedPath);
      throw error;
    } finally {
      busy = false;
    }
    return getStatus();
  }

  return {
    executablePath,
    getStatus,
    checkForUpdate,
    install: installRelease,
    update: installRelease
  };
}

module.exports = {
  assetName,
  createYtDlpToolManager,
  findExecutableOnPath,
  isNewerVersion,
  readExecutableVersion
};
