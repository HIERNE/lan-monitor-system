import React, { useEffect, useState } from 'react';
import { Icon } from '../components/Icons';
import { DEFAULT_SETTINGS, useApp } from '../context/AppContext';
import ProcessManager from '../components/commands/ProcessManager';
import {
  COMMAND_TYPES,
  createUser,
  getApiBaseUrl,
  getUsers,
  saveApiBaseUrl,
  updateUser,
} from '../services/api';

/**
 * pages/Settings.jsx - Trang Cài đặt hệ thống theo chuẩn thiết kế.
 * Lưu cấu hình vào localStorage và áp dụng trực tiếp cho WebSocket, cảnh báo và xác nhận lệnh.
 */
export default function Settings() {
  const { settings, updateSettings, health, connectionMode, refreshAll, isRefreshing, user, csrfToken, clients } = useApp();
  const [draft, setDraft] = useState(settings);
  const [serverUrl, setServerUrl] = useState(getApiBaseUrl());
  const [serverError, setServerError] = useState('');
  const [serverSaved, setServerSaved] = useState(false);
  const [users, setUsers] = useState([]);
  const [usersLoading, setUsersLoading] = useState(false);
  const [userError, setUserError] = useState('');
  const [newUsername, setNewUsername] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [newRole, setNewRole] = useState('viewer');

  useEffect(() => {
    setDraft(settings);
  }, [settings]);

  useEffect(() => {
    if (user?.role !== 'admin') return undefined;
    let active = true;
    setUsersLoading(true);
    getUsers()
      .then((result) => {
        if (active) setUsers(result);
      })
      .catch((error) => {
        if (active) setUserError(error.message || 'Không thể tải danh sách tài khoản');
      })
      .finally(() => {
        if (active) setUsersLoading(false);
      });
    return () => {
      active = false;
    };
  }, [user?.role]);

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

  const handleCreateUser = async (event) => {
    event.preventDefault();
    setUserError('');
    try {
      const created = await createUser({
        username: newUsername,
        password: newPassword,
        role: newRole,
        csrfToken,
      });
      setUsers((previous) => [...previous, created]);
      setNewUsername('');
      setNewPassword('');
      setNewRole('viewer');
    } catch (error) {
      setUserError(error.message || 'Không thể tạo tài khoản');
    }
  };

  const handleUserChange = async (username, changes) => {
    setUserError('');
    try {
      const updated = await updateUser(username, changes, csrfToken);
      setUsers((previous) => previous.map((item) => (item.username === username ? updated : item)));
    } catch (error) {
      setUserError(error.message || 'Không thể cập nhật tài khoản');
    }
  };

  const saveServerUrl = async (event) => {
    event.preventDefault();
    setServerError('');
    setServerSaved(false);
    try {
      const raw = serverUrl.trim();
      const parts = raw.split(':');
      const host = parts[0]?.trim();
      const port = Number(parts[1] || 9001);
      if (!host || !Number.isInteger(port) || port < 1 || port > 65535) {
        throw new Error('Nhập đúng dạng host:port, ví dụ 127.0.0.1:9001');
      }
      await saveApiBaseUrl(`${host}:${port}`);
      setServerUrl(`${host}:${port}`);
      setServerSaved(true);
    } catch (error) {
      setServerError(error.message || 'Địa chỉ máy chủ TCP không hợp lệ');
    }
  };

  const resetServerUrl = async () => {
    await saveApiBaseUrl('127.0.0.1:9001');
    setServerUrl('127.0.0.1:9001');
    setServerSaved(true);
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

      <section className="panel settings-server-panel">
        <div className="panel-heading">
          <div>
            <h2>Địa chỉ máy chủ TCP</h2>
            <p>Ứng dụng Desktop kết nối thẳng qua TCP Socket, không dùng HTTP/WebSocket.</p>
          </div>
          <Icon name="server" size={20} />
        </div>
        <form onSubmit={saveServerUrl} className="settings-server-form">
          <label>
            <span>Địa chỉ TCP (host:port)</span>
            <input
              className="param-input"
              type="text"
              required
              value={serverUrl}
              onChange={(event) => setServerUrl(event.target.value)}
              placeholder="127.0.0.1:9001"
            />
          </label>
          <div className="settings-server-actions">
            <button type="submit" className="primary-button">
              <Icon name="check" size={14} /> Lưu và kết nối lại
            </button>
            <button type="button" className="secondary-button" onClick={resetServerUrl}>
              Dùng mặc định (127.0.0.1:9001)
            </button>
          </div>
        </form>
        {serverError && <p className="process-error" role="alert">{serverError}</p>}
        {serverSaved && <p className="process-notice" role="status">Đã lưu địa chỉ máy chủ TCP và kết nối lại.</p>}
        <p className="process-notice">Địa chỉ hiện tại: <strong>{getApiBaseUrl()}</strong></p>
      </section>

      {user?.role === 'admin' && (
        <section className="settings-grid">
          {clients.filter((client) => client.status === 'online').map((client) => (
            <ProcessManager key={client.client_id} client={client} csrfToken={csrfToken} />
          ))}
          {clients.every((client) => client.status !== 'online') && (
            <article className="panel settings-card">
              <h3>Quản lý tiến trình</h3>
              <p>Kết nối Agent đang Online để xem hoặc kết thúc tiến trình an toàn.</p>
            </article>
          )}
        </section>
      )}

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
              <p>Các thao tác nguồn vẫn được xử lý riêng qua phiên Admin remote-access</p>
            </div>
          </div>

          <div className="settings-list">
            <label className="setting-row">
              <div>
                <strong>Xác nhận trước Shutdown/Restart</strong>
                <small>Áp dụng cho lệnh nguồn được xác nhận trong phiên remote-access</small>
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

      {user?.role === 'admin' && (
        <section className="panel settings-health-card account-management">
          <div className="panel-heading">
            <div>
              <h2>Quản lý tài khoản</h2>
              <p>Tạo tài khoản và gán quyền Viewer, Operator hoặc Admin.</p>
            </div>
          </div>
          {userError && <p className="account-error" role="alert">{userError}</p>}
          <form className="account-create-form" onSubmit={handleCreateUser}>
            <label>
              <span>Tên đăng nhập</span>
              <input
                value={newUsername}
                onChange={(event) => setNewUsername(event.target.value)}
                minLength={3}
                maxLength={64}
                required
                autoComplete="off"
              />
            </label>
            <label>
              <span>Mật khẩu tạm thời (tối thiểu 12 ký tự)</span>
              <input
                type="password"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                minLength={12}
                maxLength={256}
                required
                autoComplete="new-password"
              />
            </label>
            <label>
              <span>Vai trò</span>
              <select value={newRole} onChange={(event) => setNewRole(event.target.value)}>
                <option value="viewer">Viewer — chỉ xem</option>
                <option value="operator">Operator — gửi lệnh được phép</option>
                <option value="admin">Admin — quản trị</option>
              </select>
            </label>
            <button type="submit" className="primary-button">Tạo tài khoản</button>
          </form>
          <div className="account-list">
            {usersLoading ? (
              <p>Đang tải tài khoản...</p>
            ) : (
              users.map((account) => (
                <div className="account-row" key={account.user_id}>
                  <strong>{account.username}{account.username === user.username ? ' (bạn)' : ''}</strong>
                  <select
                    aria-label={`Vai trò ${account.username}`}
                    value={account.role}
                    disabled={account.username === user.username}
                    onChange={(event) => handleUserChange(account.username, { role: event.target.value })}
                  >
                    <option value="viewer">Viewer</option>
                    <option value="operator">Operator</option>
                    <option value="admin">Admin</option>
                  </select>
                  <label className="account-active">
                    <input
                      type="checkbox"
                      checked={account.is_active}
                      disabled={account.username === user.username}
                      onChange={(event) => handleUserChange(account.username, { is_active: event.target.checked })}
                    />
                    Đang hoạt động
                  </label>
                </div>
              ))
            )}
          </div>
        </section>
      )}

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
            <strong className="mono">
              {COMMAND_TYPES.PING_TEST}, LIST_PROCESSES, TERMINATE_PROCESS
            </strong>
          </div>
        </div>
      </section>
    </div>
  );
}
