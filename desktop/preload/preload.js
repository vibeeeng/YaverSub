const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("yaversub", {
  getBackendInfo: () => ipcRenderer.invoke("backend:info"),
  getYtDlpStatus: () => ipcRenderer.invoke("ytdlp:status"),
  checkYtDlpUpdate: (force = false) => ipcRenderer.invoke("ytdlp:checkUpdate", force === true),
  installYtDlp: () => ipcRenderer.invoke("ytdlp:install"),
  updateYtDlp: () => ipcRenderer.invoke("ytdlp:update"),
  getGroqKeyStatus: () => ipcRenderer.invoke("groq-key:status"),
  saveGroqApiKey: (apiKey) => ipcRenderer.invoke("groq-key:save", apiKey),
  removeGroqApiKey: () => ipcRenderer.invoke("groq-key:remove"),
  selectJobsDir: () => ipcRenderer.invoke("backend:selectJobsDir"),
  openJobsDir: () => ipcRenderer.invoke("backend:openJobsDir"),
  selectDownloadsDir: () => ipcRenderer.invoke("backend:selectDownloadsDir"),
  openDownloadsDir: () => ipcRenderer.invoke("backend:openDownloadsDir"),
  openDownloadedFile: (downloadId) => ipcRenderer.invoke("downloads:openFile", downloadId),
  showDownloadedFile: (downloadId) => ipcRenderer.invoke("downloads:showFile", downloadId),
  openExternal: (url) => ipcRenderer.invoke("app:openExternal", url)
});
