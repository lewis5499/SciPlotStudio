'use strict';
const {contextBridge,ipcRenderer}=require('electron');
const methods=['sample','pickData','pasteData','preview','saveProject','openProject','exportPlot','openFig','importFigData','getSettings','setSettings','tablePage','editCells','removeColumns','clearWorkspace','workspaceState','listBackups','restoreBackup','autosaveView','legendNames'];
contextBridge.exposeInMainWorld('studio',Object.fromEntries(methods.map(name=>[name,(...args)=>ipcRenderer.invoke('studio:'+name,...args)])));
