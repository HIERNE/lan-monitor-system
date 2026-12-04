import React from 'react';
import { AppProvider, useApp } from './context/AppContext';
import Sidebar from './components/layout/Sidebar';
import Header from './components/layout/Header';
import { Icon } from './components/Icons';
import Dashboard from './pages/Dashboard';
import Client, { ClientAgentView } from './pages/Client';
import ClientDetail from './pages/ClientDetail';
import ScreenMonitor from './pages/ScreenMonitor';
import CommandHistory from './pages/CommandHistory';
import Settings from './pages/Settings';
import { COMMAND_TYPES, STATUS_ONLINE, formatRelativeTime, formatUptime } from './services/api';

function AppShell() {
  const {
    activePage,
    darkMode,
    mobileNavOpen,
    setMobileNavOpen,
    screenModalClient,
    setScreenModalClient,
    openClientDetail,
    executeCommand,
    notice,
    apiError,
  } = useApp();

  if (activePage === 'clientAgent') {
    return (
      <>
        <ClientAgentView />
        {notice && (
          <div className={`toast ${notice.startsWith('Lỗi') ? 'error' : ''}`}>
            <span>
              <Icon name={notice.startsWith('Lỗi') ? 'x' : 'check'} size={14} />
            </span>
            {notice}
          </div>
        )}
      </>
    );
  }

  return (
    <div className={`admin-shell ${darkMode ? 'dark' : ''}`}>
      <Sidebar />

      <main className="admin-main">
        <Header />
        {apiError && (
          <div className="api-error-banner" role="alert">
            Không thể đồng bộ với API: {apiError}
          </div>
        )}
        {activePage === 'dashboard' && <Dashboard />}
        {activePage === 'clients' && <Client />}
        {activePage === 'clientDetail' && <ClientDetail />}
        {activePage === 'screenMonitor' && <ScreenMonitor />}
        {activePage === 'history' && <CommandHistory />}
        {activePage === 'settings' && <Settings />}
      </main>

      {mobileNavOpen && (
        <button
          type="button"
          className="mobile-nav-backdrop"
          aria-label="Đóng menu"
          onClick={() => setMobileNavOpen(false)}
        />
      )}

      {screenModalClient && (
        <div className="modal-backdrop" onMouseDown={() => setScreenModalClient(null)}>
          <div className="screen-modal" onMouseDown={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div>
                <span className={`live-tag ${screenModalClient.status === STATUS_ONLINE ? '' : 'off'}`}>
                  <i></i> {screenModalClient.status === STATUS_ONLINE ? 'LIVE TELEMETRY' : 'OFFLINE'}
                </span>
                <h2>
                  {screenModalClient.hostname} ({screenModalClient.ip_address || screenModalClient.client_id})
                </h2>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={() => setScreenModalClient(null)}
                aria-label="Đóng"
              >
                <Icon name="x" />
              </button>
            </div>

            <div className="remote-screen">
              <div className="screen-top">
                <span></span>
                <span></span>
                <span></span>
                <small>
                  {screenModalClient.hostname} — {screenModalClient.network_name || 'LAN'} · Cập nhật{' '}
                  {formatRelativeTime(screenModalClient.collected_at || screenModalClient.last_seen)}
                </small>
              </div>
              <div className="screen-content">
                <div className="screen-wallpaper">
                  <Icon name="monitor" size={44} />
                  <strong>Giám sát màn hình (Chế độ xem trước)</strong>
                  <small>
                    Thông số đồng bộ qua WebSocket; Agent/backend hiện chưa cung cấp luồng hình ảnh
                  </small>
                  <div className="screen-live-metrics">
                    <span>CPU: {screenModalClient.cpu_usage ?? '—'}%</span>
                    <span>RAM: {screenModalClient.ram_usage ?? '—'}%</span>
                    <span>Ổ đĩa: {screenModalClient.disk_usage ?? '—'}%</span>
                    <span>Uptime: {formatUptime(screenModalClient.uptime_seconds)}</span>
                  </div>
                </div>
                <div className="screen-taskbar">
                  <span>▦</span>
                  <span className="fake-search">{screenModalClient.os_name || 'Desktop OS'}</span>
                  <span>{new Date().toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}</span>
                </div>
              </div>
            </div>

            <div className="modal-foot">
              <span>
                <Icon name="activity" size={14} /> CPU {screenModalClient.cpu_usage ?? '—'}%
              </span>
              <span>RAM {screenModalClient.ram_usage ?? '—'}%</span>
              <span className="mono">{screenModalClient.client_id}</span>

              <div className="modal-foot-actions">
                <button
                  type="button"
                  className="secondary-button"
                  disabled={screenModalClient.status !== STATUS_ONLINE}
                  onClick={() =>
                    executeCommand({
                      client_id: screenModalClient.client_id,
                      command_type: COMMAND_TYPES.PING_TEST,
                      parameter: { echo: 'screen-ping' },
                    })
                  }
                >
                  <Icon name="wifi" size={14} /> Ping Test
                </button>
                <button
                  type="button"
                  className="text-button"
                  onClick={() => {
                    const id = screenModalClient.client_id;
                    setScreenModalClient(null);
                    openClientDetail(id);
                  }}
                >
                  Chi tiết máy
                </button>
                <button type="button" className="stop-button" onClick={() => setScreenModalClient(null)}>
                  Đóng phiên
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {notice && (
        <div className={`toast ${notice.startsWith('Lỗi') ? 'error' : ''}`}>
          <span>
            <Icon name={notice.startsWith('Lỗi') ? 'x' : 'check'} size={14} />
          </span>
          {notice}
        </div>
      )}
    </div>
  );
}

export default function App() {
  return (
    <AppProvider>
      <AppShell />
    </AppProvider>
  );
}
