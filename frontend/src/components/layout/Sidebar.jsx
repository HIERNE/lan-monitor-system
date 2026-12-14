import React from 'react';
import { Brand, Icon } from '../Icons';
import { useApp } from '../../context/AppContext';

export default function Sidebar() {
  const {
    clients,
    commands,
    health,
    activePage,
    setActivePage,
    mobileNavOpen,
    setMobileNavOpen,
    user,
    onLogout,
  } = useApp();

  const pendingCount = commands.filter((c) => String(c.status).toUpperCase() === 'PENDING').length;

  const navigate = (page) => {
    setActivePage(page);
    setMobileNavOpen(false);
  };

  return (
    <aside className={`sidebar ${mobileNavOpen ? 'mobile-open' : ''}`}>
      <Brand />

      <nav className="nav-list" aria-label="Điều hướng chính">
        <button
          className={`nav-item ${activePage === 'dashboard' ? 'active' : ''}`}
          onClick={() => navigate('dashboard')}
        >
          <Icon name="grid" />
          <span>Tổng quan</span>
        </button>

        <button
          className={`nav-item ${activePage === 'clients' || activePage === 'clientDetail' ? 'active' : ''}`}
          onClick={() => navigate('clients')}
        >
          <Icon name="desktop" />
          <span>Thiết bị</span>
          <b>{clients.length}</b>
        </button>

        <button
          className={`nav-item ${activePage === 'screenMonitor' ? 'active' : ''}`}
          onClick={() => navigate('screenMonitor')}
        >
          <Icon name="monitor" />
          <span>Giám sát màn hình</span>
        </button>

        <button
          className={`nav-item ${activePage === 'history' ? 'active' : ''}`}
          onClick={() => navigate('history')}
        >
          <Icon name="activity" />
          <span>Hoạt động</span>
          {pendingCount > 0 && <b>{pendingCount}</b>}
        </button>

        <button
          className={`nav-item ${activePage === 'settings' ? 'active' : ''}`}
          onClick={() => navigate('settings')}
        >
          <Icon name="settings" />
          <span>Cài đặt</span>
        </button>
      </nav>

      <div className="sidebar-bottom">
        <button className="switch-view" onClick={() => navigate('serverConsole')}>
          <Icon name="server" />
          <span>
            <small>Trung tâm hạ tầng</small>Server Console
          </span>
          <Icon name="chevron" size={16} />
        </button>

        <button
          type="button"
          className="admin-profile"
          onClick={onLogout}
          title={`Đăng xuất · TCP Server cổng ${health?.tcp_port || 9000}`}
        >
          <div className="avatar">{(user?.username || 'U').slice(0, 2).toUpperCase()}</div>
          <span>
            <strong>{user?.username}</strong>
            <small>{user?.role} · Đăng xuất</small>
          </span>
          <Icon name="chevron" size={14} />
        </button>
      </div>
    </aside>
  );
}
