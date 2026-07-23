const GROQ_KEY_SETTING = "groqApiKeyEncrypted";

function createGroqKeyStore({ safeStorage, platform, readSettings, writeSettings }) {
  function storageStatus() {
    if (!safeStorage || typeof safeStorage.isEncryptionAvailable !== "function") {
      return {
        storageAvailable: false,
        storageBackend: null,
        storageError: "secure_storage_unavailable"
      };
    }

    try {
      if (!safeStorage.isEncryptionAvailable()) {
        return {
          storageAvailable: false,
          storageBackend: null,
          storageError: "secure_storage_unavailable"
        };
      }

      const storageBackend = platform === "linux" && typeof safeStorage.getSelectedStorageBackend === "function"
        ? safeStorage.getSelectedStorageBackend()
        : null;
      if (storageBackend === "basic_text") {
        return {
          storageAvailable: false,
          storageBackend,
          storageError: "insecure_linux_backend"
        };
      }

      return {
        storageAvailable: true,
        storageBackend,
        storageError: null
      };
    } catch {
      return {
        storageAvailable: false,
        storageBackend: null,
        storageError: "secure_storage_unavailable"
      };
    }
  }

  function getStatus() {
    const settings = readSettings();
    return {
      stored: typeof settings[GROQ_KEY_SETTING] === "string" && Boolean(settings[GROQ_KEY_SETTING]),
      ...storageStatus()
    };
  }

  function getKey() {
    const settings = readSettings();
    const encrypted = settings[GROQ_KEY_SETTING];
    if (typeof encrypted !== "string" || !encrypted || !storageStatus().storageAvailable) {
      return null;
    }

    try {
      const decrypted = safeStorage.decryptString(Buffer.from(encrypted, "base64")).trim();
      return decrypted || null;
    } catch {
      return null;
    }
  }

  function save(apiKey) {
    const normalizedKey = typeof apiKey === "string" ? apiKey.trim() : "";
    if (!normalizedKey) {
      throw new Error("Groq API key is required.");
    }

    const status = storageStatus();
    if (!status.storageAvailable) {
      throw new Error("Secure storage is unavailable. Configure GROQ_API_KEY through the environment or .env file.");
    }

    const encrypted = safeStorage.encryptString(normalizedKey).toString("base64");
    writeSettings({ ...readSettings(), [GROQ_KEY_SETTING]: encrypted });
    return getStatus();
  }

  function remove() {
    const settings = readSettings();
    delete settings[GROQ_KEY_SETTING];
    writeSettings(settings);
    return getStatus();
  }

  return { getKey, getStatus, remove, save };
}

module.exports = { createGroqKeyStore };
