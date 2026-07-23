const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("yaversub", {
  getBackendInfo: () => ipcRenderer.invoke("backend:info"),
  getGroqKeyStatus: () => ipcRenderer.invoke("groq-key:status"),
  saveGroqApiKey: (apiKey) => ipcRenderer.invoke("groq-key:save", apiKey),
  removeGroqApiKey: () => ipcRenderer.invoke("groq-key:remove"),
  selectJobsDir: () => ipcRenderer.invoke("backend:selectJobsDir"),
  openJobsDir: () => ipcRenderer.invoke("backend:openJobsDir"),
  openExternal: (url) => ipcRenderer.invoke("app:openExternal", url)
});
