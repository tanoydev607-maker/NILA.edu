const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('nilaDesktop', {
  isDesktop: true,
  getStatus: () => ipcRenderer.invoke('nila:status'),
  switchBackend: (mode) => ipcRenderer.invoke('nila:switch', mode),
});
