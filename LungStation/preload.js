'use strict';

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('fa', {
  engine: () => ipcRenderer.invoke('engine:info'),
  appInfo: () => ipcRenderer.invoke('app:info'),
  win: {
    minimize: () => ipcRenderer.invoke('window:minimize'),
    maximize: () => ipcRenderer.invoke('window:maximize'),
    close: () => ipcRenderer.invoke('window:close'),
    isMaximized: () => ipcRenderer.invoke('window:isMaximized')
  },
  pickFolder: () => ipcRenderer.invoke('dialog:pickFolder'),
  saveShot: () => ipcRenderer.invoke('shot:save'),
  copyText: (text) => ipcRenderer.invoke('clipboard:write', text),
  openPath: (target) => ipcRenderer.invoke('shell:openPath', target),
  openSkillWindow: () => ipcRenderer.invoke('skill:open'),
  toggleAlwaysOnTop: () => ipcRenderer.invoke('skill:alwaysOnTop'),
  onWindowState: (cb) => ipcRenderer.on('window:state', (_e, payload) => cb(payload)),
  onEngineExit: (cb) => ipcRenderer.on('engine:exit', (_e, payload) => cb(payload))
});
contextBridge.exposeInMainWorld('lung',{archives:choose=>ipcRenderer.invoke('q:archives',!!choose),slice:a=>ipcRenderer.invoke('q:slice',a),png:b=>ipcRenderer.invoke('q:png',b),review:()=>ipcRenderer.invoke('q:review'),progress:cb=>ipcRenderer.on('q:progress',(_,t)=>cb(t)),run:p=>ipcRenderer.invoke('q:run',p),stop:()=>ipcRenderer.invoke('q:stop'),file:k=>ipcRenderer.invoke('q:file',k),save:(t,e)=>ipcRenderer.invoke('q:save',t,e)})
