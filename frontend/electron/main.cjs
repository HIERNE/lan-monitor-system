const { app, BrowserWindow, dialog } = require('electron');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');

const port = 4173;
const distDirectory = path.resolve(__dirname, '..', 'dist');
const mimeTypes = {
  '.css': 'text/css; charset=utf-8',
  '.html': 'text/html; charset=utf-8',
  '.ico': 'image/x-icon',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2',
};
let localServer;

function serveAsset(request, response) {
  let pathname;
  try {
    pathname = decodeURIComponent(new URL(request.url, `http://127.0.0.1:${port}`).pathname);
  } catch {
    response.writeHead(400).end('Invalid URL');
    return;
  }

  if (pathname === '/favicon.ico') {
    response.writeHead(204).end();
    return;
  }

  const requestedFile = path.resolve(
    distDirectory,
    pathname === '/' ? 'index.html' : `.${pathname}`
  );
  const rootPrefix = `${distDirectory}${path.sep}`;
  if (requestedFile !== path.join(distDirectory, 'index.html') && !requestedFile.startsWith(rootPrefix)) {
    response.writeHead(403).end('Forbidden');
    return;
  }

  fs.stat(requestedFile, (error, stats) => {
    if (error || !stats.isFile()) {
      response.writeHead(404).end('Not found');
      return;
    }
    response.writeHead(200, {
      'Content-Length': stats.size,
      'Content-Type': mimeTypes[path.extname(requestedFile).toLowerCase()] || 'application/octet-stream',
      'X-Content-Type-Options': 'nosniff',
    });
    fs.createReadStream(requestedFile).pipe(response);
  });
}

function createWindow() {
  const window = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 960,
    minHeight: 640,
    show: false,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.once('ready-to-show', () => window.show());
  window.loadURL(`http://127.0.0.1:${port}`);
}

app.whenReady().then(() => {
  localServer = http.createServer(serveAsset);
  localServer.on('error', (error) => {
    dialog.showErrorBox(
      'LAN Monitor không thể khởi động',
      error.code === 'EADDRINUSE'
        ? `Cổng localhost:${port} đang được sử dụng. Hãy đóng ứng dụng đang dùng cổng này rồi thử lại.`
        : error.message
    );
    app.quit();
  });
  localServer.listen(port, '127.0.0.1', createWindow);
});

app.on('before-quit', () => {
  localServer?.close();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
