const assert = require("node:assert/strict");
const test = require("node:test");

const { createGroqKeyStore } = require("./groq-key-store");

function createHarness({ platform = "win32", backend = null, encryptionAvailable = true } = {}) {
  let settings = { jobsDir: "C:\\YaverSub\\jobs" };
  let writes = 0;
  const safeStorage = {
    isEncryptionAvailable: () => encryptionAvailable,
    getSelectedStorageBackend: () => backend,
    encryptString: (value) => Buffer.from(`encrypted:${value}`, "utf-8"),
    decryptString: (value) => value.toString("utf-8").replace(/^encrypted:/, "")
  };
  const store = createGroqKeyStore({
    safeStorage,
    platform,
    readSettings: () => ({ ...settings }),
    writeSettings: (next) => {
      settings = { ...next };
      writes += 1;
    }
  });
  return {
    store,
    getSettings: () => settings,
    getWrites: () => writes
  };
}

test("encrypts the Groq API key and preserves unrelated settings", () => {
  const harness = createHarness();

  const status = harness.store.save("  gsk_private_value  ");

  assert.equal(status.stored, true);
  assert.equal(harness.store.getKey(), "gsk_private_value");
  assert.equal(harness.getSettings().jobsDir, "C:\\YaverSub\\jobs");
  assert.equal(JSON.stringify(harness.getSettings()).includes("gsk_private_value"), false);
  assert.equal(harness.getWrites(), 1);
});

test("refuses Linux basic_text storage because it is not encrypted", () => {
  const harness = createHarness({ platform: "linux", backend: "basic_text" });

  assert.throws(
    () => harness.store.save("gsk_private_value"),
    /secure storage is unavailable/i
  );
  assert.deepEqual(harness.store.getStatus(), {
    stored: false,
    storageAvailable: false,
    storageBackend: "basic_text",
    storageError: "insecure_linux_backend"
  });
  assert.equal(harness.getWrites(), 0);
});

test("removes only the encrypted Groq API key", () => {
  const harness = createHarness();
  harness.store.save("gsk_private_value");

  const status = harness.store.remove();

  assert.equal(status.stored, false);
  assert.equal(harness.store.getKey(), null);
  assert.equal(harness.getSettings().jobsDir, "C:\\YaverSub\\jobs");
  assert.equal(harness.getWrites(), 2);
});
