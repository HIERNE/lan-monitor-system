import React, { useEffect, useRef, useState } from 'react';
import { Icon } from '../components/Icons';
import StatCard from '../components/dashboard/StatCard';
import ResourceChart from '../components/dashboard/ResourceChart';
import ClientStatus from '../components/clients/ClientStatus';
import CommandForm from '../components/commands/CommandForm';
import { useApp } from '../context/AppContext';
import {
  COMMAND_TYPES,
  STATUS_OFFLINE,
  STATUS_ONLINE,
  formatBytes,
  formatRelativeTime,
  formatUptime,
} from '../services/api';

function ResourceCard({ icon, label, value, detail, color, warnThreshold = null }) {
  const percentage = value == null ? null : Number(value);
  const isOver = percentage !== null && warnThreshold !== null && percentage >= warnThreshold;
  const barColor = isOver ? 'amber' : color;

  return (
    <div className={`resource-card ${isOver ? 'warn' : ''}`}>
      <div className="resource-top">
        <span className={`resource-icon ${barColor}`}>
          <Icon name={icon} size={17} />
        </span>
        <b>{percentage === null ? '—' : `${percentage.toFixed(1)}%`}</b>
      </div>
      <p>{label}</p>
      <div className="progress">
        <i
          className={barColor}
          style={{ width: `${percentage === null ? 0 : Math.min(100, Math.max(0, percentage))}%` }}
        ></i>
      </div>
      <small title={detail}>{detail}</small>
    </div>
  );
}

export default function Dashboard() {
  const {
    clients,
    metricsHistory,
    commands,
    health,
    selectedClient,
    setSelectedClientId,
    searchQuery,
    setSearchQuery,
    setActivePage,
    openClientDetail,
    setScreenModalClient,
    refreshAll,
    isRefreshing,
    executeCommand,
    settings,
    overloadedClients,
  } = useApp();

  const [statusFilter, setStatusFilter] = useState('all');
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    if (!menuOpen) return undefined;
    const close = (e) => {
      if (menuRef.current && !menuRef.current.contains(e.target)) setMenuOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [menuOpen]);

  const onlineClients = clients.filter((c) => c.status === STATUS_ONLINE);
  const offlineCount = clients.length - onlineClients.length;
  const onlinePct = clients.length ? Math.round((onlineClients.length / clients.length) * 100) : 0;
  const pendingCommands = commands.filter((c) => String(c.status).toUpperCase() === 'PENDING').length;
  const warningCount = overloadedClients.length + pendingCommands;

  const isClientOverloaded = (client) =>
    settings.overloadAlerts &&
    client.status === STATUS_ONLINE &&
    ((client.cpu_usage != null && client.cpu_usage >= settings.overloadThreshold) ||
      (client.ram_usage != null && client.ram_usage >= settings.overloadThreshold));

  const q = searchQuery.trim().toLowerCase();
  const filtered = clients.filter((c) => {
    if (statusFilter === 'online' && c.status !== STATUS_ONLINE) return false;
    if (statusFilter === 'offline' && c.status !== STATUS_OFFLINE) return false;
    if (statusFilter === 'warning' && !isClientOverloaded(c)) return false;
    if (!q) return true;
    return (
      (c.hostname || '').toLowerCase().includes(q) ||
      (c.ip_address || '').toLowerCase().includes(q) ||
      (c.client_id || '').toLowerCase().includes(q) ||
      (c.os_name || '').toLowerCase().includes(q) ||
      (c.network_name || '').toLowerCase().includes(q)
    );
  });

  const current = selectedClient || clients[0];
  const currentSamples = current ? metricsHistory[current.client_id] || [] : [];
  const warnThreshold = settings.overloadAlerts ? settings.overloadThreshold : null;

  return (
    <div className="dashboard-content page-content">
      <section className="stat-grid">
        <StatCard
          icon="desktop"
          color="blue"
          label="Tổng thiết bị"
          value={clients.length}
          subtext={`TCP Server :${health?.tcp_port || 9000}`}
          active={statusFilter === 'all'}
          onClick={() => setStatusFilter('all')}
        />
        <StatCard
          icon="wifi"
          color="green"
          label="Đang trực tuyến"
          value={onlineClients.length}
          subtext={`${onlinePct}% tổng thiết bị`}
          active={statusFilter === 'online'}
          onClick={() => setStatusFilter((prev) => (prev === 'online' ? 'all' : 'online'))}
        />
        <StatCard
          icon="clock"
          color="amber"
          label="Cảnh báo / Đang chờ"
          value={warningCount}
          subtext={
            warningCount > 0
              ? `${overloadedClients.length} tải cao · ${pendingCommands} lệnh chờ`
              : 'Không có cảnh báo quá tải'
          }
          active={statusFilter === 'warning'}
          onClick={() => setStatusFilter((prev) => (prev === 'warning' ? 'all' : 'warning'))}
        />
        <StatCard
          icon="power"
          color="red"
          label="Ngoại tuyến"
          value={offlineCount}
          subtext="Kiểm tra kết nối"
          active={statusFilter === 'offline'}
          onClick={() => setStatusFilter((prev) => (prev === 'offline' ? 'all' : 'offline'))}
        />
      </section>

      <section className="workspace-grid">
        {/* Danh sách thiết bị bên trái */}
        <div className="device-panel panel">
          <div className="panel-heading">
            <div>
              <h2>Thiết bị trong mạng</h2>
              <p>{settings.realtimeUpdates ? 'Cập nhật theo thời gian thực' : 'Đang tạm dừng đồng bộ WS'}</p>
            </div>
            <button type="button" className="text-button" onClick={() => refreshAll(false)}>
              <Icon name="refresh" size={14} /> {isRefreshing ? 'Đang tải' : 'Làm mới'}
            </button>
          </div>

          <label className="search-box">
            <Icon name="search" size={16} />
            <input
              placeholder="Tìm tên máy, IP hoặc hệ điều hành..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
            {searchQuery && (
              <button
                type="button"
                className="clear-input"
                aria-label="Xóa tìm kiếm"
                onClick={() => setSearchQuery('')}
              >
                <Icon name="x" size={13} />
              </button>
            )}
          </label>

          {statusFilter !== 'all' && (
            <div className="filter-chip-row">
              <span>
                Bộ lọc: <strong>{statusFilter === 'online' ? 'Trực tuyến' : statusFilter === 'offline' ? 'Ngoại tuyến' : 'Tải cao'}</strong>
              </span>
              <button type="button" onClick={() => setStatusFilter('all')}>
                Bỏ lọc
              </button>
            </div>
          )}

          <div className="device-list">
            {filtered.length === 0 ? (
              <div className="empty-state">
                {clients.length === 0 ? 'Chưa có thiết bị nào kết nối TCP Server.' : 'Không tìm thấy thiết bị phù hợp.'}
              </div>
            ) : (
              filtered.map((client) => {
                const overloaded = isClientOverloaded(client);
                const symbolTone =
                  client.status !== STATUS_ONLINE ? 'offline' : overloaded ? 'warning' : 'online';
                return (
                  <button
                    type="button"
                    key={client.client_id}
                    className={`device-row ${current?.client_id === client.client_id ? 'selected' : ''}`}
                    onClick={() => setSelectedClientId(client.client_id)}
                  >
                    <span className={`device-symbol ${symbolTone}`}>
                      <Icon name="desktop" size={18} />
                    </span>
                    <span className="device-name">
                      <strong>{client.hostname}</strong>
                      <small>{client.ip_address || client.client_id}</small>
                    </span>
                    <ClientStatus status={client.status} warning={overloaded} />
                    <Icon name="chevron" size={15} />
                  </button>
                );
              })
            )}
          </div>

          <button type="button" className="all-devices" onClick={() => setActivePage('clients')}>
            Xem tất cả thiết bị <Icon name="chevron" size={14} />
          </button>
        </div>

        {/* Cột chi tiết & điều khiển bên phải */}
        {current ? (
          <div className="details-column">
            <div className="detail-panel panel">
              <div className="machine-header">
                <div className="machine-title">
                  <span
                    className={`device-symbol ${
                      current.status !== STATUS_ONLINE
                        ? 'offline'
                        : isClientOverloaded(current)
                          ? 'warning'
                          : 'online'
                    } large`}
                  >
                    <Icon name="desktop" />
                  </span>
                  <div>
                    <span className={`status-line ${current.status}`}>
                      <i></i>
                      {current.status === STATUS_ONLINE ? 'ĐANG TRỰC TUYẾN' : 'NGOẠI TUYẾN'}
                    </span>
                    <h2>{current.hostname}</h2>
                    <p>
                      {current.network_name || 'LAN'} · {current.ip_address || '—'}
                    </p>
                  </div>
                </div>

                <div className="machine-actions" ref={menuRef}>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => openClientDetail(current.client_id)}
                  >
                    Chi tiết <Icon name="chevron" size={14} />
                  </button>
                  <button
                    type="button"
                    className="icon-button"
                    aria-label="Tác vụ thiết bị"
                    onClick={() => setMenuOpen((prev) => !prev)}
                  >
                    <Icon name="more" size={17} />
                  </button>

                  {menuOpen && (
                    <div className="dropdown-menu">
                      <button
                        type="button"
                        onClick={() => {
                          setMenuOpen(false);
                          openClientDetail(current.client_id);
                        }}
                      >
                        <Icon name="cpu" size={14} /> Xem chi tiết phần cứng
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setMenuOpen(false);
                          setScreenModalClient(current);
                        }}
                      >
                        <Icon name="monitor" size={14} /> Mở giám sát màn hình
                      </button>
                      <button
                        type="button"
                        disabled={current.status !== STATUS_ONLINE}
                        onClick={() => {
                          setMenuOpen(false);
                          executeCommand({
                            client_id: current.client_id,
                            command_type: COMMAND_TYPES.PING_TEST,
                            parameter: { echo: 'pong' },
                          });
                        }}
                      >
                        <Icon name="wifi" size={14} /> Gửi Ping Test nhanh
                      </button>
                    </div>
                  )}
                </div>
              </div>

              <div className="resource-title">
                <h3>Tài nguyên hệ thống</h3>
                <span>
                  <i></i> Cập nhật {formatRelativeTime(current.collected_at || current.last_seen)}
                </span>
              </div>

              <div className="resource-grid">
                <ResourceCard
                  icon="cpu"
                  label="CPU"
                  value={current.cpu_usage}
                  detail={
                    current.cpu_name
                      ? `${current.cpu_name}${current.cpu_cores ? ` (${current.cpu_cores}C/${current.cpu_threads || '—'}T)` : ''}`
                      : `${current.cpu_cores || '—'} lõi / ${current.cpu_threads || '—'} luồng`
                  }
                  color="blue"
                  warnThreshold={warnThreshold}
                />
                <ResourceCard
                  icon="activity"
                  label="Bộ nhớ RAM"
                  value={current.ram_usage}
                  detail={`${formatBytes(current.ram_used)} / ${formatBytes(current.ram_total)}`}
                  color="violet"
                  warnThreshold={warnThreshold}
                />
                <ResourceCard
                  icon="storage"
                  label="Ổ đĩa hệ thống"
                  value={current.disk_usage}
                  detail={`${formatBytes(current.disk_used)} / ${formatBytes(current.disk_total)}`}
                  color="cyan"
                />
              </div>

              <div className="info-grid">
                <div>
                  <span>HỆ ĐIỀU HÀNH</span>
                  <strong>{current.os_name || '—'}</strong>
                </div>
                <div>
                  <span>THỜI GIAN HOẠT ĐỘNG</span>
                  <strong>{formatUptime(current.uptime_seconds)}</strong>
                </div>
                <div>
                  <span>ĐỊA CHỈ MAC</span>
                  <strong className="mono">{current.mac_address || current.client_id}</strong>
                </div>
                <div>
                  <span>CARD MẠNG</span>
                  <strong>
                    {current.network_name || 'LAN'}
                    {current.status === STATUS_ONLINE && <em className="agent-badge">Trực tuyến</em>}
                  </strong>
                </div>
              </div>
            </div>

            <CommandForm client={current} onSendCommand={executeCommand} />
            <ResourceChart samples={currentSamples} hostname={current.hostname} />
          </div>
        ) : (
          <div className="panel empty-state">
            <p>Chưa có dữ liệu thiết bị từ Backend API.</p>
            <button type="button" className="primary-button" onClick={() => refreshAll(false)}>
              <Icon name="refresh" size={14} /> Thử đồng bộ lại
            </button>
          </div>
        )}
      </section>
    </div>
  );
}