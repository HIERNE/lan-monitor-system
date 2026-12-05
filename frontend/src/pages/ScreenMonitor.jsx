import React, { useMemo, useState } from 'react';
import { Icon } from '../components/Icons';
import { useApp } from '../context/AppContext';
import { STATUS_ONLINE } from '../services/api';

/**
 * pages/ScreenMonitor.jsx - Trang Giám sát màn hình trực tiếp theo chuẩn thiết kế.
 * Hiển thị lưới màn hình các thiết bị và mở modal theo dõi telemetry trực tiếp.
 */
export default function ScreenMonitor() {
  const { clients, setScreenModalClient, settings, refreshAll } = useApp();
  const [filterMode, setFilterMode] = useState('online');
  const [query, setQuery] = useState('');

  const onlineClients = useMemo(
    () => clients.filter((c) => c.status === STATUS_ONLINE),
    [clients],
  );

  const visibleClients = useMemo(() => {
    const base = filterMode === 'online' ? onlineClients : clients;
    const q = query.trim().toLowerCase();
    if (!q) return base;
    return base.filter(
      (c) =>
        (c.hostname || '').toLowerCase().includes(q) ||
        (c.ip_address || '').toLowerCase().includes(q) ||
        (c.network_name || '').toLowerCase().includes(q),
    );
  }, [clients, onlineClients, filterMode, query]);

  return (
    <div className="dashboard-content page-content">
      <div className="page-intro">
        <div>
          <h2>Giám sát màn hình</h2>
          <p>Hiển thị trạng thái và telemetry. Agent/backend hiện chưa cung cấp luồng hình ảnh.</p>
        </div>

        <div className="screen-toolbar">
          <div className="filter-group">
            <button
              type="button"
              className={`text-button ${filterMode === 'online' ? 'active' : ''}`}
              onClick={() => setFilterMode('online')}
            >
              Trực tuyến ({onlineClients.length})
            </button>
            <button
              type="button"
              className={`text-button ${filterMode === 'all' ? 'active' : ''}`}
              onClick={() => setFilterMode('all')}
            >
              Tất cả ({clients.length})
            </button>
          </div>

          <span className="secure">
            <Icon name="shield" size={14} /> Chế độ chỉ xem
          </span>
        </div>
      </div>

      {clients.length > 0 && (
        <div className="screen-search-row">
          <label className="search-box">
            <Icon name="search" size={16} />
            <input
              placeholder="Lọc theo tên máy hoặc địa chỉ IP..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
        </div>
      )}

      {visibleClients.length === 0 ? (
        <div className="panel empty-state">
          <p>
            {clients.length === 0
              ? 'Chưa có thiết bị nào kết nối TCP Server.'
              : 'Không có thiết bị trực tuyến phù hợp bộ lọc.'}
          </p>
          <div className="empty-actions">
            {filterMode === 'online' && clients.length > 0 && (
              <button
                type="button"
                className="secondary-button"
                onClick={() => setFilterMode('all')}
              >
                Xem cả thiết bị ngoại tuyến
              </button>
            )}
            <button type="button" className="primary-button" onClick={() => refreshAll(false)}>
              <Icon name="refresh" size={14} /> Làm mới danh sách
            </button>
          </div>
        </div>
      ) : (
        <section className="screen-grid">
          {visibleClients.map((client) => {
            const isOnline = client.status === STATUS_ONLINE;
            const cpu = client.cpu_usage == null ? null : Math.round(client.cpu_usage);
            const isOver =
              settings.overloadAlerts &&
              isOnline &&
              cpu !== null &&
              cpu >= settings.overloadThreshold;

            return (
              <button
                type="button"
                key={client.client_id}
                className={`screen-card panel ${!isOnline ? 'is-offline' : ''}`}
                onClick={() => setScreenModalClient(client)}
              >
                <div className="screen-viewport">
                  <span className={`screen-badge ${isOnline ? 'live' : 'off'}`}>
                    <i></i>
                    {isOnline ? 'ONLINE' : 'OFFLINE'}
                  </span>

                  <span className="screen-ip-tag mono">{client.ip_address || client.client_id}</span>

                  <div className="screen-mockup">
                    <div className="mockup-main">
                      <span>{client.os_name || 'Client Desktop'}</span>
                    </div>
                    <div className="mockup-side">
                      <div>
                        <small>RAM {client.ram_usage == null ? '—' : `${Math.round(client.ram_usage)}%`}</small>
                      </div>
                      <div>
                        <small>Disk {client.disk_usage == null ? '—' : `${Math.round(client.disk_usage)}%`}</small>
                      </div>
                    </div>
                  </div>

                  <span className="screen-hover-cta">
                    <Icon name="monitor" size={14} /> Xem telemetry
                  </span>
                </div>

                <div className="screen-card-foot">
                  <div>
                    <strong>{client.hostname}</strong>
                    <small>{client.network_name || client.os_name || client.ip_address}</small>
                  </div>
                  <span className={`cpu-chip ${isOver ? 'warn' : ''}`}>
                    {cpu === null ? '—' : `${cpu}% CPU`}
                  </span>
                </div>
              </button>
            );
          })}
        </section>
      )}
    </div>
  );
}
