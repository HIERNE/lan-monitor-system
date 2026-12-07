import React, { useEffect, useRef, useState } from 'react';
import { Icon } from '../Icons';
import { useApp } from '../../context/AppContext';
import { STATUS_OFFLINE, formatRelativeTime } from '../../services/api';

const PAGE_TITLES = {
  dashboard: 'Trung tâm giám sát',
  clients: 'Quản lý thiết bị',
  clientDetail: 'Chi tiết thiết bị',
  screenMonitor: 'Giám sát màn hình',
  history: 'Hoạt động',
  settings: 'Cài đặt hệ thống',
};

export default function Header() {
  const {
    activePage,
    setActivePage,
    setMobileNavOpen,
    connectionMode,
    lastSyncAt,
    refreshAll,
    isRefreshing,
    darkMode,
    toggleDarkMode,
    clients,
    overloadedClients,
    events,
    unreadEventCount,
    markAllEventsRead,
    openClientDetail,
    health,
  } = useApp();

  const [notifOpen, setNotifOpen] = useState(false);
  const notifRef = useRef(null);

  useEffect(() => {
    if (!notifOpen) return undefined;
    const handleClickOutside = (e) => {
      if (notifRef.current && !notifRef.current.contains(e.target)) {
        setNotifOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [notifOpen]);

  const offlineClients = clients.filter((c) => c.status === STATUS_OFFLINE);
  const hasAlertDot = unreadEventCount > 0 || overloadedClients.length > 0 || offlineClients.length > 0;

  let statusClass = connectionMode;
  let statusText = 'Hệ thống ổn định';
  if (connectionMode === 'connecting') {
    statusText = 'Đang kết nối WS...';
  } else if (connectionMode === 'offline' || connectionMode === 'error') {
    statusText = 'Mất kết nối WS';
  } else if (overloadedClients.length > 0) {
    statusClass = 'warning';
    statusText = `${overloadedClients.length} thiết bị tải cao`;
  }

  const toggleNotif = () => {
    const next = !notifOpen;
    setNotifOpen(next);
    if (next) markAllEventsRead();
  };

  return (
    <header className="topbar">
      <div className="topbar-left">
        <button className="mobile-menu" aria-label="Mở menu" onClick={() => setMobileNavOpen(true)}>
          <Icon name="menu" />
        </button>

        <div>
          <p className="eyebrow">HỆ THỐNG NỘI BỘ</p>
          <h1>{PAGE_TITLES[activePage] || 'NetWatch'}</h1>
        </div>
      </div>

      <div className="top-actions">
        <button
          type="button"
          className={`system-ok ${statusClass}`}
          onClick={() => refreshAll(false)}
          title={`Đồng bộ gần nhất: ${formatRelativeTime(lastSyncAt)} · DB: ${health?.database === false ? 'Lỗi' : 'Sẵn sàng'} · Nhấn để làm mới`}
        >
          <span className={isRefreshing ? 'spinning-dot' : ''}></span>
          {statusText}
        </button>

        <div className="notif-wrapper" ref={notifRef}>
          <button
            type="button"
            className="icon-button"
            aria-label="Thông báo hệ thống"
            title="Thông báo & cảnh báo"
            onClick={toggleNotif}
          >
            <Icon name="bell" size={17} />
            {hasAlertDot && <i className="notif-dot" />}
          </button>

          {notifOpen && (
            <div className="notif-popover" role="dialog" aria-label="Trung tâm thông báo">
              <div className="notif-head">
                <strong>Thông báo hệ thống</strong>
                <button
                  type="button"
                  className="notif-link"
                  onClick={() => {
                    setNotifOpen(false);
                    setActivePage('history');
                  }}
                >
                  Xem hoạt động
                </button>
              </div>

              <div className="notif-body">
                {overloadedClients.map((client) => (
                  <button
                    type="button"
                    key={`warn-${client.client_id}`}
                    className="notif-item warn"
                    onClick={() => {
                      setNotifOpen(false);
                      openClientDetail(client.client_id);
                    }}
                  >
                    <span className="notif-badge warn">
                      <Icon name="alert" size={14} />
                    </span>
                    <div>
                      <strong>{client.hostname} quá tải tài nguyên</strong>
                      <small>
                        CPU {client.cpu_usage ?? 0}% · RAM {client.ram_usage ?? 0}%
                      </small>
                    </div>
                  </button>
                ))}

                {offlineClients.slice(0, 3).map((client) => (
                  <button
                    type="button"
                    key={`off-${client.client_id}`}
                    className="notif-item"
                    onClick={() => {
                      setNotifOpen(false);
                      openClientDetail(client.client_id);
                    }}
                  >
                    <span className="notif-badge off">
                      <Icon name="power" size={14} />
                    </span>
                    <div>
                      <strong>{client.hostname} đang ngoại tuyến</strong>
                      <small>Lần cuối: {formatRelativeTime(client.last_seen)}</small>
                    </div>
                  </button>
                ))}

                {events.slice(0, 6).map((ev) => (
                  <button
                    type="button"
                    key={ev.id}
                    className="notif-item"
                    onClick={() => {
                      setNotifOpen(false);
                      if (ev.client_id) openClientDetail(ev.client_id);
                    }}
                  >
                    <span className={`notif-badge ${ev.kind}`}>
                      <Icon
                        name={ev.kind === 'warning' ? 'alert' : ev.kind === 'offline' ? 'power' : 'activity'}
                        size={14}
                      />
                    </span>
                    <div>
                      <strong>{ev.title}</strong>
                      <small>
                        {ev.detail} · {formatRelativeTime(ev.timestamp)}
                      </small>
                    </div>
                  </button>
                ))}

                {overloadedClients.length === 0 && offlineClients.length === 0 && events.length === 0 && (
                  <div className="notif-empty">Chưa có cảnh báo hay sự kiện mới.</div>
                )}
              </div>
            </div>
          )}
        </div>

        <button
          type="button"
          className="icon-button"
          aria-label={darkMode ? 'Chế độ sáng' : 'Chế độ tối'}
          title={darkMode ? 'Chế độ sáng' : 'Chế độ tối'}
          onClick={toggleDarkMode}
        >
          <Icon name={darkMode ? 'sun' : 'moon'} size={17} />
        </button>
      </div>
    </header>
  );
}
