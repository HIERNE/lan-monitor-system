const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('netwatch', {
  rpc: (action, params = {}) => ipcRenderer.invoke('netwatch:rpc', action, params),
  getServer: () => ipcRenderer.invoke('netwatch:getServer'),
  setServer: (host, port) => ipcRenderer.invoke('netwatch:setServer', { host, port }),
  onEvent: (callback) => {
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on('netwatch:event', handler);
    return () => ipcRenderer.removeListener('netwatch:event', handler);
  },
  onStatus: (callback) => {
    const handler = (_event, status) => callback(status);
    ipcRenderer.on('netwatch:status', handler);
    return () => ipcRenderer.removeListener('netwatch:status', handler);
  },
});
