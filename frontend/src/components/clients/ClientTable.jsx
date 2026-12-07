import React, { useMemo, useState } from 'react';
import { Icon } from '../Icons';
import ClientStatus from './ClientStatus';
import { useApp } from '../../context/AppContext';
import {
  COMMAND_TYPES,
  STATUS_OFFLINE,
  STATUS_ONLINE,
  formatRelativeTime,
} from '../../services/api';

/**
 * components/clients/ClientTable.jsx - Bảng danh sách máy trạm theo chuẩn thiết kế Quản lý thiết bị.
 */
export default function ClientTable({ clients, onSelectClient, onQuickPing }) {
  const { settings, setScreenModalClient } = useApp();
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');

  const onlineCount = clients.filter((c) => c.status === STATUS_ONLINE).length;
  const offlineCount = clients.length - onlineCount;

  const isOverloaded = (client) =>
    settings.overloadAlerts &&
    client.status === STATUS_ONLINE &&
    ((client.cpu_usage != null && client.cpu_usage >= settings.overloadThreshold) ||
      (client.ram_usage != null && client.ram_usage >= settings.overloadThreshold));

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return clients.filter((c) => {
      if (statusFilter !== 'all' && c.status !== statusFilter) return false;
      if (!q) return true;
      return (
        (c.hostname || '').toLowerCase().includes(q) ||
        (c.client_id || '').toLowerCase().includes(q) ||
        (c.ip_address || '').toLowerCase().includes(q) ||
        (c.os_name || '').toLowerCase().includes(q) ||
        (c.network_name || '').toLowerCase().includes(q)
      );
    });
  }, [clients, query, statusFilter]);

  return (
    <section className="panel device-table-panel">
      <div className="table-tools">
        <label className="search-box">
          <Icon name="search" size={16} />
          <input
            placeholder="Tìm tên máy, người dùng hoặc địa chỉ IP..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {query && (
            <button
              type="button"
              className="clear-input"
              aria-label="Xóa tìm kiếm"
              onClick={() => setQuery('')}
            >
              <Icon name="x" size={13} />
            </button>
          )}
        </label>

        <div className="filter-group">
          <button
            type="button"
            className={`text-button ${statusFilter === 'all' ? 'active' : ''}`}
            onClick={() => setStatusFilter('all')}
          >
            Tất cả ({clients.length})
          </button>
          <button
            type="button"
            className={`text-button ${statusFilter === STATUS_ONLINE ? 'active' : ''}`}
            onClick={() => setStatusFilter(STATUS_ONLINE)}
          >
            Online ({onlineCount})
          </button>
          <button
            type="button"
            className={`text-button ${statusFilter === STATUS_OFFLINE ? 'active' : ''}`}
            onClick={() => setStatusFilter(STATUS_OFFLINE)}
          >
            Offline ({offlineCount})
          </button>
          <span className="status-pill online live-counter" title="Số thiết bị đang trực tuyến">
            <i></i>
            {onlineCount} Online
          </span>
        </div>
      </div>

      <div className="device-table">
        <div className="table-row table-head">
          <span>THIẾT BỊ</span>
          <span>ĐỊA CHỈ IP</span>
          <span>TÀI NGUYÊN</span>
          <span>TRẠNG THÁI</span>
          <span>THAO TÁC</span>
        </div>

        {filtered.length === 0 ? (
          <div className="empty-state">
            {clients.length === 0 ? 'Chưa có thiết bị nào từ Server.' : 'Không tìm thấy thiết bị phù hợp.'}
          </div>
        ) : (
          filtered.map((client) => {
            const isOffline = client.status !== STATUS_ONLINE;
            const overloaded = isOverloaded(client);
            const symbolTone = isOffline ? 'offline' : overloaded ? 'warning' : 'online';
            return (
              <div className="table-row" key={client.client_id}>
                <div className="table-device">
                  <span className={`device-symbol ${symbolTone}`}>
                    <Icon name="desktop" size={18} />
                  </span>
                  <span>
                    <strong>{client.hostname}</strong>
                    <small>
                      {client.network_name || client.client_id} · {client.os_name || 'Chưa rõ OS'}
                    </small>
                  </span>
                </div>

                <div>
                  <span className="mono" style={{ display: 'block' }}>
                    {client.ip_address || '—'}
                  </span>
                  <small className="sub-meta">{formatRelativeTime(client.last_seen)}</small>
                </div>

                <div className="usage-pair">
                  <span>
                    CPU <b>{client.cpu_usage == null ? '—' : `${Math.round(client.cpu_usage)}%`}</b>
                  </span>
                  <span>
                    RAM <b>{client.ram_usage == null ? '—' : `${Math.round(client.ram_usage)}%`}</b>
                  </span>
                  <span>
                    Ổ đĩa <b>{client.disk_usage == null ? '—' : `${Math.round(client.disk_usage)}%`}</b>
                  </span>
                </div>

                <div>
                  <ClientStatus status={client.status} warning={overloaded} />
                </div>

                <div className="row-actions">
                  <button
                    type="button"
                    className="manage-button"
                    onClick={() => onSelectClient(client.client_id)}
                  >
                    Điều khiển <Icon name="chevron" size={13} />
                  </button>
                  <button
                    type="button"
                    className="icon-mini-button"
                    title="Giám sát màn hình"
                    onClick={() => setScreenModalClient(client)}
                  >
                    <Icon name="monitor" size={14} />
                  </button>
                  {onQuickPing && (
                    <button
                      type="button"
                      className="icon-mini-button"
                      disabled={isOffline}
                      title="Gửi PING_TEST nhanh"
                      onClick={() =>
                        onQuickPing({
                          client_id: client.client_id,
                          command_type: COMMAND_TYPES.PING_TEST,
                          parameter: { echo: 'pong' },
                        })
                      }
                    >
                      <Icon name="wifi" size={14} />
                    </button>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>
    </section>
  );
}
