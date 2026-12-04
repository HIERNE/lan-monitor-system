import React, { useEffect, useState } from 'react';
import { Icon } from '../components/Icons';
import { DEFAULT_SETTINGS, useApp } from '../context/AppContext';

/**
 * pages/Settings.jsx - Trang Cài đặt hệ thống theo chuẩn thiết kế.
 * Lưu cấu hình vào localStorage và áp dụng trực tiếp cho WebSocket, cảnh báo và xác nhận lệnh.
 */
export default function Settings() {
  const { settings, updateSettings, health, connectionMode, refreshAll, isRefreshing } = useApp();
  const [draft, setDraft] = useState(settings);

  useEffect(() => {
    setDraft(settings);
  }, [settings]);

  const isDirty = JSON.stringify(draft) !== JSON.stringify(settings);

  const toggleField = (field) => {
    setDraft((prev) => ({ ...prev, [field]: !prev[field] }));
  };

  const handleSave = () => {
    updateSettings(draft);
  };

  const handleReset = () => {
    setDraft(DEFAULT_SETTINGS);
    updateSettings(DEFAULT_SETTINGS);
  };

  return (
    <div className="dashboard-content page-content">
      <div className="page-intro">
        <div>
          <h2>Cài đặt hệ thống</h2>
          <p>Cấu hình giám sát, cảnh báo và quyền điều khiển.</p>
        </div>

        <div className="settings-actions">
          {isDirty && (
            <button type="button" className="secondary-button" onClick={() => setDraft(settings)}>
              Hủy thay đổi
            </button>
          )}
          <button type="button" className="primary-button" onClick={handleSave}>
            <Icon name="check" size={15} /> Lưu thay đổi
          </button>
        </div>
      </div>

      <section className="settings-grid">
        {/* Card 1: Giám sát tài nguyên */}
        <article className="panel settings-card">
          <div className="settings-card-head">
            <span className="settings-icon blue">
              <Icon name="activity" size={18} />
            </span>
            <div>
              <h3>Giám sát tài nguyên</h3>
              <p>Chu kỳ nhận thông tin từ Client Agent</p>
            </div>
          </div>

          <div className="settings-list">
            <label className="setting-row">
              <div>
                <strong>Cập nhật thời gian thực</strong>
                <small>Đồng bộ CPU, RAM và ổ đĩa mỗi 5 giây qua WebSocket</small>
              </div>
              <input
                type="checkbox"
                className="setting-checkbox"
                checked={draft.realtimeUpdates}
                onChange={() => toggleField('realtimeUpdates')}
              />
            </label>

            <div className="setting-row-group">
              <label className="setting-row">
                <div>
                  <strong>Cảnh báo quá tải</strong>
                  <small>Thông báo khi CPU hoặc RAM vượt {draft.overloadThreshold}%</small>
                </div>
                <input
                  type="checkbox"
                  className="setting-checkbox"
                  checked={draft.overloadAlerts}
                  onChange={() => toggleField('overloadAlerts')}
                />
              </label>

              {draft.overloadAlerts && (
                <div className="threshold-bar">
                  <span>Ngưỡng cảnh báo:</span>
                  <input
                    type="range"
                    min="50"
                    max="99"
                    value={draft.overloadThreshold}
                    onChange={(e) =>
                      setDraft((prev) => ({ ...prev, overloadThreshold: Number(e.target.value) }))
                    }
                  />
                  <strong className="mono">{draft.overloadThreshold}%</strong>
                </div>
              )}
            </div>
          </div>
        </article>

        {/* Card 2: Bảo mật điều khiển */}
        <article className="panel settings-card">
          <div className="settings-card-head">
            <span className="settings-icon green">
              <Icon name="shield" size={18} />
            </span>
            <div>
              <h3>Bảo mật điều khiển</h3>
              <p>Tùy chọn xác nhận sẽ áp dụng khi backend hỗ trợ lệnh tương ứng</p>
            </div>
          </div>

          <div className="settings-list">
            <label className="setting-row">
              <div>
                <strong>Xác nhận trước Shutdown/Restart</strong>
                <small>Hiện backend chỉ cho phép PING_TEST; tùy chọn này chưa áp dụng</small>
              </div>
              <input
                type="checkbox"
                className="setting-checkbox"
                checked={draft.confirmBeforeShutdown}
                onChange={() => toggleField('confirmBeforeShutdown')}
              />
            </label>

          </div>
        </article>
      </section>

      {/* Thông tin hạ tầng Backend trực tiếp */}
      <section className="panel settings-health-card">
        <div className="panel-heading">
          <div>
            <h2>Trạng thái kết nối máy chủ</h2>
            <p>Thông số thời gian thực từ endpoint /api/health và WebSocket</p>
          </div>
          <div className="settings-actions">
            <button type="button" className="secondary-button" onClick={handleReset}>
              Khôi phục mặc định
            </button>
            <button type="button" className="text-button" onClick={() => refreshAll(false)}>
              <Icon name="refresh" size={14} /> {isRefreshing ? 'Đang kiểm tra...' : 'Kiểm tra kết nối'}
            </button>
          </div>
        </div>

        <div className="info-grid">
          <div>
            <span>CƠ SỞ DỮ LIỆU MYSQL</span>
            <strong>{health ? (health.database ? 'Đang kết nối (OK)' : 'Không khả dụng') : 'Chưa xác định'}</strong>
          </div>
          <div>
            <span>CỔNG TCP AGENT</span>
            <strong className="mono">{health?.tcp_port ? `TCP :${health.tcp_port}` : 'TCP :9000'}</strong>
          </div>
          <div>
            <span>PHIÊN WEBSOCKET</span>
            <strong>
              {connectionMode === 'live' ? 'Đang hoạt động' : 'Chưa kết nối'}
              {health?.websocket_clients != null ? ` (${health.websocket_clients} client)` : ''}
            </strong>
          </div>
          <div>
            <span>ALLOWLIST LỆNH (GIỮA KỲ)</span>
            <strong className="mono">PING_TEST</strong>
          </div>
        </div>
      </section>
    </div>
  );
}
