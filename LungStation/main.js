'use strict';

const { app, BrowserWindow, protocol, net, ipcMain, dialog, nativeTheme, Menu, session, clipboard, shell, screen } = require('electron');
const path = require('node:path');
const fs = require('node:fs');
const url = require('node:url');
const { spawn } = require('node:child_process');

const ROOT = __dirname;
const OFFLINE = fs.existsSync(path.join(ROOT,'offline.json'))
const RUNTIME = path.resolve(ROOT,'../runtime')
const PY = path.join(RUNTIME,'python.exe')
function pythonEnv(){
  if(!OFFLINE)return process.env
  const env={...process.env}
  for(const key of Object.keys(env))if(/^(PATH$|CONDA|VIRTUAL_ENV|PYTHON|CUDA_PATH|CUDA_HOME|TORCH_HOME|NNUNET|TOTALSEG|MKL_|OPENBLAS_|OMP_)/i.test(key))delete env[key]
  const win=process.env.SystemRoot
  return {...env,Path:[RUNTIME,path.join(RUNTIME,'DLLs'),path.join(win,'System32'),win].join(';'),
    PYTHONIOENCODING:'utf-8',PYTHONDONTWRITEBYTECODE:'1',MPLBACKEND:'Agg',HF_HUB_OFFLINE:'1'}
}
// Writable state must never live inside the bundle (app.asar / read-only install dir).
const USER_ROOT = app.isPackaged ? app.getPath('userData') : ROOT;
const APP_ICON = [
  path.join(ROOT, 'build', 'icon.ico'),
  path.join(process.resourcesPath || ROOT, 'build', 'icon.ico')
].find((candidate) => {
  try {
    return fs.existsSync(candidate);
  } catch {
    return false;
  }
});
const RENDERER = path.join(ROOT, 'renderer');
const ENGINE_DIR = path.join(ROOT, 'engine');
const LOG_DIR = path.join(USER_ROOT, 'logs');
const XEL_ROOT = path.join(ROOT, 'node_modules', 'xel');

// ---------------------------------------------------------------- cli options
// packaged: argv = [exe, ...args]; dev: [electron, appPath, ...args]
const argv = process.argv.slice(app.isPackaged ? 1 : 2);
function flag(name, fallback = null) {
  const hit = argv.find((a) => a === `--${name}` || a.startsWith(`--${name}=`));
  if (!hit) return fallback;
  const eq = hit.indexOf('=');
  return eq >= 0 ? hit.slice(eq + 1) : (argv[argv.indexOf(hit) + 1] || true);
}

const DEV = Boolean(flag('dev', false));
const OPEN_CASE = flag('open', '');
const SHOT_PATH = flag('shot', null);
const SHOT_DELAY = Number(flag('shot-delay', 1800));

// ------------------------------------------------------------------- config
function configFile() {
  // packaged builds keep their settings (and cache/logs) in the user profile
  return app.isPackaged
    ? path.join(USER_ROOT, 'config.json')
    : path.join(ROOT, 'config.json');
}

function readConfig() {
  const file = configFile();
  const defaults = {
    dataRoot: app.getPath('documents'),
    python: '',
    cacheDir: '',
    maxDisplayDim: 1400,
    vrMaxDim: 640
  };
  if(app.isPackaged)Object.assign(defaults,JSON.parse(fs.readFileSync(path.join(ROOT,'config.json'),'utf8')))
  if(!fs.existsSync(file))return defaults
  try {
    // A UTF-8 BOM makes JSON.parse throw, and the catch below would silently
    // fall back to the default data root — the UI would then show "0 samples"
    // with no hint that the saved folder was never read.
    const text = fs.readFileSync(file, 'utf-8').replace(/^\uFEFF/, '');
    return Object.assign(defaults, JSON.parse(text));
  } catch (err) {
    console.warn('config read failed, using defaults:', err && err.message);
    return defaults;
  }
}

function writeConfig(cfg) {
  try {
    fs.mkdirSync(path.dirname(configFile()), { recursive: true });
    fs.writeFileSync(configFile(), JSON.stringify(cfg, null, 2), 'utf-8');
  } catch (err) {
    log('config write failed:', err.message);
  }
}
const CONFIG = readConfig();
if(OFFLINE){
 CONFIG.python=PY
 CONFIG.cacheDir=path.join(USER_ROOT,'offline-cache')
 const empty=path.join(USER_ROOT,'DICOM')
 fs.mkdirSync(empty,{recursive:true})
 if(!CONFIG.dataRoot||!fs.existsSync(CONFIG.dataRoot))CONFIG.dataRoot=empty
}
let RESULTS=CONFIG.resultsRoot||(OFFLINE?path.join(USER_ROOT,'results'):path.join(ROOT,'results'))
const archiveIndex=require('./archive_index')
ipcMain.handle('q:archives',async(_,choose)=>{
 if(choose){
  const pick=await dialog.showOpenDialog(mainWindow,{title:'选择六例存档目录',properties:['openDirectory']})
  if(!pick.canceled){
    let dir=pick.filePaths[0]
    if(/^(JNDX|grid_study)$/i.test(path.basename(dir)))dir=path.dirname(dir)
    const index=await archiveIndex(dir)
    if(!index.path)throw Error('目录中没有可用的 CASE_01 至 CASE_06 结果')
    RESULTS=CONFIG.resultsRoot=dir
    writeConfig(CONFIG)
    return index
  }
 }
 return archiveIndex(RESULTS)
})

if (!fs.existsSync(LOG_DIR)) fs.mkdirSync(LOG_DIR, { recursive: true });
const logStream = fs.createWriteStream(path.join(LOG_DIR, 'app.log'), { flags: 'a' });
function log(...args) {
  const line = `[${new Date().toISOString()}] ${args.join(' ')}`;
  logStream.write(line + '\n');
  if (DEV) console.log(line);
}

// ----------------------------------------------------- custom app:// protocol
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.woff2': 'font/woff2',
  '.ftl': 'text/plain; charset=utf-8'
};

protocol.registerSchemesAsPrivileged([
  { scheme: 'app', privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true } }
]);

function resolveAppUrl(requestUrl) {
  const u = new URL(requestUrl);
  const rel = decodeURIComponent(u.pathname).replace(/^\/+/, '');
  if (u.host === 'xel') return path.join(XEL_ROOT, rel);
  if (u.host === 'app' || u.host === '') return path.join(RENDERER, rel || 'index.html');
  return path.join(RENDERER, rel);
}

function registerAppProtocol() {
  const handler = async (request) => {
    const filePath = resolveAppUrl(request.url);
    if (!filePath.startsWith(ROOT)) {
      return new Response('forbidden', { status: 403 });
    }
    try {
      const data = await fs.promises.readFile(filePath);
      const ext = path.extname(filePath).toLowerCase();
      return new Response(data, {
        status: 200,
        headers: { 'content-type': MIME[ext] || 'application/octet-stream' }
      });
    } catch (err) {
      return new Response(`not found: ${decodeURIComponent(new URL(request.url).pathname)}`,
        { status: 404 });
    }
  };

  if (typeof protocol.handle === 'function') {
    protocol.handle('app', handler);
    return;
  }
  // Electron < 25 fallback
  protocol.registerBufferProtocol('app', (request, callback) => {
    const filePath = resolveAppUrl(request.url);
    fs.readFile(filePath, (err, data) => {
      if (err) return callback({ error: -6 });
      const ext = path.extname(filePath).toLowerCase();
      callback({ mimeType: MIME[ext] || 'application/octet-stream', data });
    });
  });
}

// ------------------------------------------------------------------- engine
const engine = {
  child: null,
  info: null,
  ready: null,
  resolveReady: null,
  rejectReady: null,
  exited: false
};

function startEngine() {
  engine.ready = new Promise((resolve, reject) => {
    engine.resolveReady = resolve;
    engine.rejectReady = reject;
  });

  // Packaged builds ship a frozen sidecar (PyInstaller) under resources/engine;
  // dev runs use the interpreter from config.json / PATH.
  const exeName = process.platform === 'win32' ? 'faceatlas.exe' : 'faceatlas';
  const frozenExe = path.join(process.resourcesPath || ROOT, 'engine', exeName);
  const packaged = app.isPackaged && fs.existsSync(frozenExe);
  const runtimeRoot = USER_ROOT;
  const cacheDir = CONFIG.cacheDir || path.join(runtimeRoot, 'cache');
  const logsDir = path.join(runtimeRoot, 'logs');

  const commonArgs = [
    '--root', CONFIG.dataRoot,
    '--cache', cacheDir,
    '--logs', logsDir,
    '--max-dim', String(CONFIG.maxDisplayDim || 1400),
    '--vr-dim', String(CONFIG.vrMaxDim || 640),
    '--mem-budget-gb', String(CONFIG.memBudgetGB || 12),
    '--port', '0',
    '--quiet'
  ];

  let engineBin;
  let args;
  let cwd;
  if (packaged) {
    engineBin = frozenExe;
    args = commonArgs;
    cwd = path.dirname(frozenExe);
  } else {
    engineBin = OFFLINE ? PY : (CONFIG.python && fs.existsSync(CONFIG.python) ? CONFIG.python : 'python');
    args = ['-B','-X','utf8','-u','-m', 'faceatlas', ...commonArgs];
    cwd = ENGINE_DIR;
  }
  log(`spawn engine: ${engineBin} ${args.join(' ')} (packaged=${packaged})`);
  engine.child = spawn(engineBin, args, {
    cwd,
    windowsHide: true,
    env: Object.assign({}, pythonEnv(), {
      PYTHONDONTWRITEBYTECODE: '1',
      PYTHONIOENCODING: 'utf-8',
      PYTHONUNBUFFERED: '1',
      PYTHONPATH: ENGINE_DIR,
      FA_APP_ROOT: runtimeRoot,
      FA_BUNDLE_ROOT: process.resourcesPath || ROOT
    })
  });

  let buffer = '';
  engine.child.stdout.setEncoding('utf-8');
  engine.child.stdout.on('data', (chunk) => {
    buffer += chunk;
    let idx;
    while ((idx = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, idx).trim();
      buffer = buffer.slice(idx + 1);
      if (!line) continue;
      if (!line.startsWith('FA_READY ')) log('engine>', line);
      if (line.startsWith('FA_READY ')) {
        engine.info = JSON.parse(line.slice('FA_READY '.length));
        engine.resolveReady(engine.info);
      }
    }
  });
  engine.child.stderr.setEncoding('utf-8');
  engine.child.stderr.on('data', (chunk) => {
    const text = String(chunk).trim();
    if (text) log('engine!', text);
  });
  engine.child.on('exit', (code, signal) => {
    engine.exited = true;
    log(`engine exited code=${code} signal=${signal}`);
    if (!engine.info) engine.rejectReady(new Error(`engine exited early (code ${code})`));
    for (const win of BrowserWindow.getAllWindows()) {
      win.webContents.send('engine:exit', { code, signal });
    }
  });
  engine.child.on('error', (err) => {
    log('engine spawn error', String(err));
    if (!engine.info) engine.rejectReady(err);
  });
}

function stopEngine() {
  if (engine.child && !engine.exited) {
    log('stopping engine');
    try { engine.child.kill(); } catch { /* ignore */ }
  }
}

// ------------------------------------------------------------------- window
let mainWindow = null;

function createWindow() {
  mainWindow = new BrowserWindow({
    icon: APP_ICON,
    width: 1680,
    height: 980,
    minWidth: 1180,
    minHeight: 720,
    backgroundColor: '#0a0e14',
    show: false,
    frame: false,
    titleBarStyle: 'hidden',
    webPreferences: {
      preload: path.join(ROOT, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      spellcheck: false,
      webgl: true
    }
  });

  mainWindow.once('ready-to-show', () => mainWindow.show());
  mainWindow.loadURL('app://app/index.html');
  mainWindow.on('maximize', () => mainWindow.webContents.send('window:state', { maximized: true }));
  mainWindow.on('unmaximize', () => mainWindow.webContents.send('window:state', { maximized: false }));
  mainWindow.webContents.on('render-process-gone', (_e, details) => log('renderer gone', JSON.stringify(details)));
  mainWindow.webContents.on('console-message', (_e, level, message) => log('renderer>', message));
  log('launch options', JSON.stringify({ OPEN_CASE, SHOT_PATH, DEV }));

  if (DEV) mainWindow.webContents.openDevTools({ mode: 'detach' });

  mainWindow.webContents.on('did-finish-load', () => {
    if(flag('dashboard')) setTimeout(async()=>{
      const state=await mainWindow.webContents.executeJavaScript(`(async()=>{
        const tabs=document.querySelectorAll('#station x-tab')
        const wait=()=>new Promise(done=>setTimeout(done,250))
        tabs[1].click();await wait()
        tabs[0].click();await wait()
        if(!document.getElementById('qct').hidden)return 'switch failed'
        tabs[1].click();await wait()
        const c=document.getElementById('cases')
        document.getElementById('variant').value='${flag('mapped-shot')?'mapped':flag('standard-shot')?'normalized':'native'}'
        c.value='CASE_01';c.dispatchEvent(new Event('change'))
        return document.getElementById('qct').hidden?'dashboard hidden':'ok'
      })()`)
      log('Dashboard check',state)
      if(flag('qc-shot')) await mainWindow.webContents.executeJavaScript(`(async()=>{
        const b=document.getElementById('qcView')
        for(let n=0;b.disabled && n<40;n++)await new Promise(r=>setTimeout(r,150))
        b.click()
      })()`)
    },900)
    if (SHOT_PATH) scheduleShot(String(SHOT_PATH));
  });
}

async function scheduleShot(target) {
  // wait for the renderer to report a ready layout + first frames
  const deadline = Date.now() + Number(flag('shot-timeout', 180000));
  const waitReady = async () => {
    while (Date.now() < deadline) {
      const ready = await mainWindow.webContents.executeJavaScript('Boolean(window.__FA_READY)').catch(() => false);
      if (ready) return true;
      await new Promise((r) => setTimeout(r, 400));
    }
    return false;
  };
  const ok = await waitReady();
  log('shot: ready =', ok);
  await new Promise((r) => setTimeout(r, SHOT_DELAY));
  try {
    const image = await mainWindow.webContents.capturePage();
    const out = path.isAbsolute(target) ? target : path.join(ROOT, target);
    fs.mkdirSync(path.dirname(out), { recursive: true });
    fs.writeFileSync(out, image.toPNG());
    log('shot written', out);
  } catch (err) {
    log('shot failed', String(err));
  }
  app.quit();
}

// --------------------------------------------------------------- skill window
let skillWindow = null;

async function openSkillWindow() {
  if (skillWindow && !skillWindow.isDestroyed()) {
    skillWindow.show();
    skillWindow.focus();
    return true;
  }
  const base = mainWindow && !mainWindow.isDestroyed() ? mainWindow.getBounds() : { x: 120, y: 120, width: 1600 };
  skillWindow = new BrowserWindow({
    icon: APP_ICON,
    width: 980,
    height: 720,
    x: Math.min(base.x + 320, Math.max(0, (screen.getPrimaryDisplay().workAreaSize.width || 1600) - 1020)),
    y: base.y + 120,
    minWidth: 720,
    minHeight: 480,
    frame: false,
    show: false,
    backgroundColor: '#070a0f',
    title: 'Face-Atlas · 分工况流水线',
    webPreferences: {
      preload: path.join(ROOT, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false
    }
  });
  skillWindow.setMenuBarVisibility(false);
  skillWindow.loadURL('app://app/skill.html');
  skillWindow.once('ready-to-show', () => skillWindow.show());
  skillWindow.webContents.on('console-message', (_e, _level, message) => log('skill>', message));
  skillWindow.on('closed', () => { skillWindow = null; });
  if (DEV) skillWindow.webContents.openDevTools({ mode: 'detach' });
  return true;
}

ipcMain.handle('skill:open', () => openSkillWindow());
ipcMain.handle('skill:alwaysOnTop', () => {
  if (!skillWindow || skillWindow.isDestroyed()) return false;
  const next = !skillWindow.isAlwaysOnTop();
  skillWindow.setAlwaysOnTop(next, 'floating');
  return next;
});

// --------------------------------------------------------------------- ipc
ipcMain.handle('engine:info', async () => {
  return {
    info: await engine.ready,
    launch: { openCase: OPEN_CASE, dev: DEV },
    config: { dataRoot: CONFIG.dataRoot }
  };
});

ipcMain.handle('window:minimize', () => mainWindow && mainWindow.minimize());
ipcMain.handle('window:maximize', () => {
  if (!mainWindow) return false;
  if (mainWindow.isMaximized()) mainWindow.unmaximize();
  else mainWindow.maximize();
  return mainWindow.isMaximized();
});
ipcMain.handle('window:close', () => mainWindow && mainWindow.close());
ipcMain.handle('window:isMaximized', () => Boolean(mainWindow && mainWindow.isMaximized()));

ipcMain.handle('dialog:pickFolder', async () => {
  const res = await dialog.showOpenDialog(mainWindow, {
    title: '选择 DICOM 样本根目录',
    defaultPath: CONFIG.dataRoot,
    properties: ['openDirectory']
  });
  if (res.canceled || !res.filePaths.length) return null;
  CONFIG.dataRoot = res.filePaths[0];
  writeConfig(CONFIG);
  return CONFIG.dataRoot;
});

ipcMain.handle('shot:save', async () => {
  if (!mainWindow) return null;
  const image = await mainWindow.webContents.capturePage();
  const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
  const res = await dialog.showSaveDialog(mainWindow, {
    title: '保存截图',
    defaultPath: path.join(ROOT, 'shots', `face-atlas-${stamp}.png`),
    filters: [{ name: 'PNG', extensions: ['png'] }, { name: 'JPEG', extensions: ['jpg'] }]
  });
  if (res.canceled || !res.filePath) return null;
  fs.mkdirSync(path.dirname(res.filePath), { recursive: true });
  fs.writeFileSync(res.filePath, res.filePath.toLowerCase().endsWith('.jpg')
    ? image.toJPEG(92)
    : image.toPNG());
  return res.filePath;
});

ipcMain.handle('app:info', () => ({ version: app.getVersion(), electron: process.versions.electron }));

ipcMain.handle('shell:openPath', async (_event, target) => {
  if (!target) return '';
  return shell.openPath(String(target));
});

ipcMain.handle('clipboard:write', (_event, text) => {
  clipboard.writeText(String(text ?? ''));
  return true;
});

// ---------------------------------------------------------------------- app
app.commandLine.appendSwitch('force-color-profile', 'srgb');

if (process.platform === 'win32') app.setAppUserModelId('org.lungstation.qct');

app.whenReady().then(async () => {
  Menu.setApplicationMenu(null);
  nativeTheme.themeSource = 'dark';
  registerAppProtocol();
  session.defaultSession.webRequest.onHeadersReceived((details, callback) => {
    callback({ responseHeaders: details.responseHeaders });
  });
  if(OFFLINE&&[PY,path.join(RUNTIME,'Lib','site-packages','torch','lib','torch_cpu.dll')].some(f=>!fs.existsSync(f))){
    dialog.showErrorBox('离线环境不完整','请使用完整离线安装程序重新安装。')
    return app.quit()
  }
  startEngine();
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  stopEngine();
  app.quit();
});

app.on('before-quit', stopEngine);
ipcMain.handle('q:review',async()=>{
 const file=path.join(RESULTS,'grid_study','review.html')
 if(!fs.existsSync(file))return '本机未找到六例对照报告'
 const viewer=new BrowserWindow({title:'JNDX · 三方案对照',width:1280,height:900,backgroundColor:'#101e27',webPreferences:{sandbox:true,contextIsolation:true,nodeIntegration:false}})
 viewer.webContents.setWindowOpenHandler(()=>({action:'deny'}))
 viewer.webContents.on('will-navigate',(e,link)=>{
    e.preventDefault()
    if(link.startsWith('file:')){
      const dest=url.fileURLToPath(link)
      if(path.dirname(dest)===path.dirname(file)&&dest.endsWith('.csv'))shell.showItemInFolder(dest)
    }
 })
 await viewer.loadFile(file)
 return ''
})
let activeQct,viewFolder,reader
function endView(){
 const old=viewFolder
 viewFolder=null
 if(reader){reader.kill();reader=null}
 discardView(old)
}
function discardView(old){
 if(old&&path.dirname(old)===path.resolve(app.getPath('temp'))&&path.basename(old).startsWith('lung-view-')){
   try{fs.rmSync(old,{recursive:true,force:true,maxRetries:8,retryDelay:100})}
   catch(err){log('view cleanup failed',err.message)}
 }
}
app.on('before-quit',()=>{stopQct();endView()})
ipcMain.handle('q:slice',(_,args)=>{
 if(!viewFolder||activeQct)return ''
 if(!reader){
   const proc=reader=spawn(CONFIG.python||'python',['-B','-u',path.join(ROOT,'slice_cache.py'),viewFolder],{cwd:ROOT,windowsHide:true,env:pythonEnv()})
   proc.pending=[]
   proc.stdin.on('error',()=>{})
   proc.on('error',err=>log('view error',err.message))
   proc.on('close',()=>{if(reader===proc)reader=null;proc.pending.splice(0).forEach(fn=>fn(''))})
   require('node:readline').createInterface({input:proc.stdout}).on('line',s=>proc.pending.shift()?.(s))
 }
 return new Promise(resolve=>{reader.pending.push(resolve);reader.stdin.write(JSON.stringify(args)+'\n')})
})
ipcMain.handle('q:png',async(_,base64)=>{
 if(typeof base64!=='string'||!base64.startsWith('iVBORw0KGgo'))return false
 const r=await dialog.showSaveDialog(mainWindow,{defaultPath:'Lung-QCT.png',filters:[{name:'PNG',extensions:['png']}]})
 if(!r.canceled){await fs.promises.writeFile(r.filePath,Buffer.from(base64,'base64'));return true}
})
ipcMain.handle('q:run',(_,p)=>new Promise((resolve,reject)=>{
 if(activeQct)return reject(Error('已有任务运行中'))
 const editing=!!p.correction
 if(editing&&(!viewFolder||p.probeGpu||p.case||p.preflightOnly||p.discover))return reject(Error('请重新计算主序列'))
 let pending
 if(!p.probeGpu&&!editing&&!p.previewGap)endView()
 if(/^CASE_0[1-6]$/.test(p.case)&&['mapped','normalized'].includes(p.variant)){
   const file=path.join(RESULTS,'grid_study',p.case,p.variant==='mapped'?'mapped':'','result.json')
   return fs.promises.readFile(file,'utf8').then(JSON.parse).then(resolve,reject)
 }
 if(!p.probeGpu&&!p.case&&!p.preflightOnly&&!p.discover&&!p.previewGap)pending=fs.mkdtempSync(path.join(app.getPath('temp'),'lung-view-'))
 const proc=activeQct=spawn(CONFIG.python||'python',['-B','-X','utf8',path.join(ROOT,p.probeGpu?'gpu_runtime.py':'qct.py')],{windowsHide:true,cwd:ROOT,env:{...pythonEnv(),LUNG_DEVICE:p.device==='cpu'||flag('cpu')?'cpu':'auto',PYTHONDONTWRITEBYTECODE:'1',LUNG_VIEW:pending||'',LUNG_RESULTS:RESULTS,LUNG_CACHE:CONFIG.cacheDir||path.join(USER_ROOT,'cache')}})
 let out='',err=''
 proc.stdout.setEncoding('utf8').on('data',v=>out+=v)
 require('node:readline').createInterface({input:proc.stderr,crlfDelay:Infinity}).on('line',line=>{
   if(line.startsWith('QCT ')){
     if(!_.sender.isDestroyed())_.sender.send('q:progress',line.slice(4))
   }else err=(err+line+'\n').slice(-16000)
 })
 proc.on('error',reject)
 proc.stdin.on('error',()=>{})
 proc.on('close',code=>{
   activeQct=null
   try{
     if(code!==0)throw Error(err.trim().split('\n').pop()||'任务已停止')
     const next=JSON.parse(out)
     if(editing&&(!next.stack||next.editor?.key!==p.correction.key))throw Error('修订结果缺少匹配的图层')
     if(pending){endView();viewFolder=pending}
     resolve(next)
   }catch(e){discardView(pending);reject(e)}
 })
 proc.stdin.end(JSON.stringify(p))
}))
function stopQct(){
 if(!activeQct)return
 if(process.platform==='win32')spawn('taskkill.exe',['/PID',String(activeQct.pid),'/T','/F'],{windowsHide:true})
 else activeQct.kill()
}
ipcMain.handle('q:stop',stopQct)

ipcMain.handle('q:file',async(_,kind)=>{
 const r=await dialog.showOpenDialog(mainWindow,{properties:[kind==='dir'?'openDirectory':'openFile'],filters:kind==='dir'?[]:[{name:kind,extensions:[kind]}]})
 if(r.canceled)return ''
 return kind==='json'?fs.readFileSync(r.filePaths[0],'utf8'):r.filePaths[0]
})
ipcMain.handle('q:save',async(_,txt,ext)=>{
 if(!['csv','json'].includes(ext))return
 const r=await dialog.showSaveDialog(mainWindow,{defaultPath:'Lung-QCT.'+ext,filters:[{name:ext,extensions:[ext]}]})
 if(!r.canceled){fs.writeFileSync(r.filePath,(ext==='csv'?'\ufeff':'')+txt);return true}
})
