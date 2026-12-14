const { app, BrowserWindow, dialog, ipcMain } = require('electron');
const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');
const tls = require('node:tls');

const distDirectory = path.resolve(__dirname, '..', 'dist');
const caCertificatePath = app.isPackaged
  ? path.join(process.resourcesPath, 'certs', 'ca.crt')
  : path.resolve(__dirname, '..', '..', 'certs', 'ca.crt');
const MAX_ADMIN_REQUEST_BYTES = 65_536;
const MAX_ADMIN_RESPONSE_BYTES = 1_048_576;

let mainWindow = null;
let serverHost = '127.0.0.1';
let serverPort = 9001;
let sessionToken = null;
let caCertificate = null;

let tcpSocket = null;
let tcpConnected = false;
let recvBuffer = Buffer.alloc(0);
let reqCounter = 0;
let reconnectTimer = null;
const pendingRequests = new Map();

function broadcastStatus(mode) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('netwatch:status', mode);
  }
}

function rejectAllPending(reason) {
  for (const [, entry] of pendingRequests.entries()) {
    clearTimeout(entry.timer);
    entry.reject(new Error(reason));
  }
  pendingRequests.clear();
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connectTcp();
  }, 2000);
}

function connectTcp() {
  if (tcpSocket) {
    tcpSocket.removeAllListeners();
    tcpSocket.destroy();
    tcpSocket = null;
  }
  tcpConnected = false;

  broadcastStatus('connecting');
  let sock;
  try {
    sock = tls.connect({
      host: serverHost,
      port: serverPort,
      ca: caCertificate,
      minVersion: 'TLSv1.2',
      rejectUnauthorized: true,
      servername: net.isIP(serverHost) ? undefined : serverHost,
      checkServerIdentity: (_hostname, certificate) =>
        tls.checkServerIdentity(serverHost, certificate),
    });
  } catch (error) {
    console.error(`Không thể tạo kết nối TLS tới ${serverHost}:${serverPort}`, error);
    broadcastStatus('offline');
    scheduleReconnect();
    return;
  }
  sock.setNoDelay(true);
  tcpSocket = sock;

  sock.on('secureConnect', () => {
    tcpConnected = true;
    recvBuffer = Buffer.alloc(0);
    broadcastStatus('live');
  });

  sock.on('data', (chunk) => {
    recvBuffer = Buffer.concat([recvBuffer, chunk]);
    let idx;
    while ((idx = recvBuffer.indexOf(0x0a)) !== -1) {
      const lineBuffer = recvBuffer.subarray(0, idx);
      recvBuffer = recvBuffer.subarray(idx + 1);
      if (lineBuffer.length > MAX_ADMIN_RESPONSE_BYTES) {
        sock.destroy(new Error('Thông điệp Admin TCP vượt giới hạn'));
        return;
      }
      const line = lineBuffer.toString('utf8').trim();
      if (!line) continue;
      handleIncomingLine(line);
    }
    if (recvBuffer.length > MAX_ADMIN_RESPONSE_BYTES) {
      sock.destroy(new Error('Bộ đệm Admin TCP vượt giới hạn'));
    }
  });

  sock.on('error', (error) => {
    console.error(`Lỗi TLS tới ${serverHost}:${serverPort}: ${error.message}`);
  });

  sock.on('close', () => {
    const wasConnected = tcpConnected;
    tcpConnected = false;
    if (wasConnected) {
      rejectAllPending('Mất kết nối TCP tới Server');
    }
    broadcastStatus('offline');
    scheduleReconnect();
  });
}

function handleIncomingLine(line) {
  let msg;
  try {
    msg = JSON.parse(line);
  } catch {
    return;
  }

  if (msg.id && pendingRequests.has(msg.id)) {
    const entry = pendingRequests.get(msg.id);
    pendingRequests.delete(msg.id);
    clearTimeout(entry.timer);

    if (msg.ok) {
      entry.resolve(msg.data);
    } else {
      const err = new Error(msg.error || `Lỗi TCP RPC (${msg.status || 500})`);
      err.status = msg.status || 500;
      entry.reject(err);
    }
    return;
  }

  if (msg.event && mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('netwatch:event', msg.event);
  }
}

function sendRpc(action, params = {}) {
  return new Promise((resolve, reject) => {
    if (!tcpSocket || !tcpConnected) {
      reject(new Error(`Không kết nối được TCP Server (${serverHost}:${serverPort})`));
      return;
    }

    const id = `rpc-${++reqCounter}`;
    const timer = setTimeout(() => {
      pendingRequests.delete(id);
      reject(new Error(`Hết thời gian chờ phản hồi (${action})`));
    }, 15000);

    pendingRequests.set(id, { resolve, reject, timer });

    const payload = JSON.stringify({
      id,
      action,
      params,
      token: sessionToken,
    });
    if (Buffer.byteLength(payload, 'utf8') > MAX_ADMIN_REQUEST_BYTES) {
      clearTimeout(timer);
      pendingRequests.delete(id);
      reject(new Error('Yêu cầu Admin TCP vượt giới hạn kích thước'));
      return;
    }
    tcpSocket.write(`${payload}\n`, 'utf8');
  });
}

ipcMain.handle('netwatch:getServer', () => ({
  host: serverHost,
  port: serverPort,
  connected: tcpConnected,
}));

ipcMain.handle('netwatch:setServer', (_event, config) => {
  const cleanHost = String(config?.host || '').trim();
  const cleanPort = Number(config?.port);
  if (
    !cleanHost ||
    /\s/.test(cleanHost) ||
    cleanHost.length > 253 ||
    !Number.isInteger(cleanPort) ||
    cleanPort < 1 ||
    cleanPort > 65535
  ) {
    throw new Error('Địa chỉ Server không hợp lệ; cổng phải từ 1 đến 65535');
  }
  serverHost = cleanHost;
  serverPort = cleanPort;
  sessionToken = null;
  if (reconnectTimer) {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }
  connectTcp();
  return { host: serverHost, port: serverPort };
});

ipcMain.handle('netwatch:rpc', async (_event, action, params) => {
  try {
    const result = await sendRpc(action, params);
    if (action === 'auth.login' && result?.session_token) {
      sessionToken = result.session_token;
    } else if (action === 'auth.logout') {
      sessionToken = null;
    }
    return { __rpcOk: true, data: result };
  } catch (err) {
    return {
      __rpcOk: false,
      status: err?.status || 500,
      error: err?.message || 'Lỗi kết nối TCP RPC',
    };
  }
});

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 960,
    minHeight: 640,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
    broadcastStatus(tcpConnected ? 'live' : 'connecting');
  });
  mainWindow.loadFile(path.join(distDirectory, 'index.html'));
}

app.whenReady().then(() => {
  try {
    caCertificate = fs.readFileSync(caCertificatePath);
  } catch (error) {
    dialog.showErrorBox(
      'Không tìm thấy CA của Server',
      `Không thể đọc chứng chỉ CA tại:\n${caCertificatePath}\n\n${error.message}`,
    );
    app.quit();
    return;
  }
  connectTcp();
  createWindow();
});

app.on('before-quit', () => {
  if (reconnectTimer) clearTimeout(reconnectTimer);
  if (tcpSocket) {
    tcpSocket.removeAllListeners();
    tcpSocket.destroy();
  }
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
