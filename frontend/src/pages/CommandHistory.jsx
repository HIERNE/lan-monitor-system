import React, { useMemo, useState } from 'react';
import { Icon } from '../components/Icons';
import { useApp } from '../context/AppContext';
import { formatClockTime, formatRelativeTime } from '../services/api';

/**
 * pages/CommandHistory.jsx - Trang Hoạt động hệ thống:
 * Tab 1: Nhật ký lệnh điều khiển (CommandModel từ API).
 * Tab 2: Dòng sự kiện thời gian thực (WebSocket online/offline/cảnh báo/kết quả lệnh).
 */
export default function CommandHistory() {
  const { commands, clients, events, openClientDetail, refreshAll, isRefreshing } = useApp();
  const [activeTab, setActiveTab] = useState('commands');
  const [statusFilter, setStatusFilter] = useState('all');
  const [query, setQuery] = useState('');

  const hostById = useMemo(() => {
    const map = {};
    for (const c of clients) map[c.client_id] = c.hostname;
    return map;
  }, [clients]);

  const filteredCommands = useMemo(() => {
    const q = query.trim().toLowerCase();
    return commands.filter((cmd) => {
      if (statusFilter !== 'all' && String(cmd.status).toLowerCase() !== statusFilter) return false;
      if (!q) return true;
      const host = (hostById[cmd.client_id] || '').toLowerCase();
      return (
        (cmd.command_id || '').toLowerCase().includes(q) ||
        (cmd.command_type || '').toLowerCase().includes(q) ||
        (cmd.client_id || '').toLowerCase().includes(q) ||
        host.includes(q) ||
        (cmd.result_message || '').toLowerCase().includes(q)
      );
    });
  }, [commands, statusFilter, query, hostById]);

  const filteredEvents = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return events;
    return events.filter(
      (ev) =>
        (ev.title || '').toLowerCase().includes(q) ||
        (ev.detail || '').toLowerCase().includes(q) ||
        (ev.client_id || '').toLowerCase().includes(q),
    );
  }, [events, query]);

  const countBy = (st) => commands.filter((c) => String(c.status).toLowerCase() === st).length;

  return (
    <div className="dashboard-content page-content">
      <div className="page-intro">
        <div>
          <h2>Hoạt động & Nhật ký điều khiển</h2>
          <p>Theo dõi vòng đời lệnh (PENDING → SUCCESS / FAILED) và sự kiện WebSocket trực tiếp.</p>
        </div>
        <button type="button" className="secondary-button" onClick={() => refreshAll(false)}>
          <Icon name="refresh" size={15} /> {isRefreshing ? 'Đang đồng bộ...' : 'Đồng bộ nhật ký'}
        </button>
      </div>

      <div className="activity-tabs">
        <button
          type="button"
          className={`text-button ${activeTab === 'commands' ? 'active' : ''}`}
          onClick={() => setActiveTab('commands')}
        >
          <Icon name="terminal" size={14} /> Nhật ký lệnh ({commands.length})
        </button>
        <button
          type="button"
          className={`text-button ${activeTab === 'events' ? 'active' : ''}`}
          onClick={() => setActiveTab('events')}
        >
          <Icon name="activity" size={14} /> Sự kiện phiên trực tiếp ({events.length})
        </button>
      </div>

      {activeTab === 'commands' ? (
        <section className="panel device-table-panel">
          <div className="table-tools">
            <label className="search-box">
              <Icon name="search" size={16} />
              <input
                placeholder="Tìm command_id, loại lệnh, hostname hoặc kết quả..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>

            <div className="filter-group">
              <button
                type="button"
                className={`text-button ${statusFilter === 'all' ? 'active' : ''}`}
                onClick={() => setStatusFilter('all')}
              >
                Tất cả ({commands.length})
              </button>
              <button
                type="button"
                className={`text-button ${statusFilter === 'success' ? 'active' : ''}`}
                onClick={() => setStatusFilter('success')}
              >
                SUCCESS ({countBy('success')})
              </button>
              <button
                type="button"
                className={`text-button ${statusFilter === 'failed' ? 'active' : ''}`}
                onClick={() => setStatusFilter('failed')}
              >
                FAILED ({countBy('failed')})
              </button>
              <button
                type="button"
                className={`text-button ${statusFilter === 'pending' ? 'active' : ''}`}
                onClick={() => setStatusFilter('pending')}
              >
                PENDING ({countBy('pending')})
              </button>
            </div>
          </div>

          <div className="device-table">
            <div className="table-row history-row table-head">
              <span>Command ID</span>
              <span>Thiết bị đích</span>
              <span>Loại lệnh / Tham số</span>
              <span>Trạng thái</span>
              <span>Kết quả</span>
              <span>Thời điểm</span>
            </div>

            {filteredCommands.length === 0 ? (
              <div className="empty-state">Không có bản ghi lệnh phù hợp.</div>
            ) : (
              filteredCommands.map((cmd) => (
                <div className="table-row history-row" key={cmd.command_id}>
                  <span className="mono">{cmd.command_id}</span>

                  <div>
                    <button
                      type="button"
                      className="text-button"
                      style={{ padding: '4px 8px' }}
                      onClick={() => openClientDetail(cmd.client_id)}
                    >
                      {hostById[cmd.client_id] || cmd.client_id}
                    </button>
                  </div>

                  <div>
                    <strong style={{ display: 'block' }}>{cmd.command_type}</strong>
                    <small className="mono" style={{ fontSize: 10 }}>
                      {JSON.stringify(cmd.parameter || {})}
                    </small>
                  </div>

                  <div>
                    <span className={`status-pill ${String(cmd.status).toLowerCase()}`}>
                      <i></i>
                      {cmd.status}
                    </span>
                  </div>

                  <span className="cmd-result-msg">
                    {cmd.result_message || '—'}
                    {cmd.exit_code !== null && cmd.exit_code !== undefined ? ` (exit: ${cmd.exit_code})` : ''}
                  </span>

                  <span className="mono">{formatClockTime(cmd.finished_at || cmd.sent_at || cmd.created_at)}</span>
                </div>
              ))
            )}
          </div>
        </section>
      ) : (
        <section className="panel device-table-panel">
          <div className="table-tools">
            <label className="search-box">
              <Icon name="search" size={16} />
              <input
                placeholder="Lọc sự kiện theo tên máy hoặc nội dung..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
          </div>

          <div className="event-feed">
            {filteredEvents.length === 0 ? (
              <div className="empty-state">
                Chưa có sự kiện WebSocket nào trong phiên làm việc hiện tại.
              </div>
            ) : (
              filteredEvents.map((ev) => (
                <div className="event-row" key={ev.id}>
                  <span className={`notif-badge ${ev.kind}`}>
                    <Icon
                      name={ev.kind === 'warning' ? 'alert' : ev.kind === 'offline' ? 'power' : 'activity'}
                      size={15}
                    />
                  </span>
                  <div className="event-body">
                    <strong>{ev.title}</strong>
                    <small>{ev.detail}</small>
                  </div>
                  <span className="event-time mono">{formatRelativeTime(ev.timestamp)}</span>
                  {ev.client_id && (
                    <button
                      type="button"
                      className="manage-button"
                      onClick={() => openClientDetail(ev.client_id)}
                    >
                      Chi tiết <Icon name="chevron" size={12} />
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        </section>
      )}
    </div>
  );
}
