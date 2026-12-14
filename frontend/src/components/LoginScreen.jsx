import React, { useState } from 'react';
import { Brand, Icon } from './Icons';
import { getApiBaseUrl, saveApiBaseUrl } from '../services/api';

const ROLE_LABELS = {
  admin: 'Quản trị viên',
  operator: 'Người vận hành',
  viewer: 'Chỉ xem',
};

export default function LoginScreen({ onLogin, error, onRetry }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [apiUrl, setApiUrl] = useState(getApiBaseUrl());
  const [apiUrlError, setApiUrlError] = useState('');
  const [showServerConfig, setShowServerConfig] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    try {
      await onLogin(username.trim(), password);
    } catch {
      setPassword('');
    } finally {
      setSubmitting(false);
    }
  };

  const saveApiUrl = async (event) => {
    event.preventDefault();
    setApiUrlError('');
    try {
      const raw = apiUrl.trim();
      const parts = raw.split(':');
      const host = parts[0]?.trim();
      const port = Number(parts[1] || 9001);
      if (!host || !Number.isInteger(port) || port < 1 || port > 65535) {
        throw new Error('Nhập đúng dạng host:port, ví dụ 127.0.0.1:9001');
      }
      await saveApiBaseUrl(`${host}:${port}`);
      setShowServerConfig(false);
      if (onRetry) onRetry();
    } catch (err) {
      setApiUrlError(err.message || 'Địa chỉ TCP không hợp lệ');
    }
  };

  return (
    <main className="login-page">
      <section className="login-card">
        <Brand />
        <div className="login-heading">
          <h1>Đăng nhập NetWatch</h1>
          <p>Đăng nhập bằng tài khoản được quản trị viên cấp.</p>
        </div>

        {error && (
          <div className="login-error" role="alert">
            <Icon name="alert" size={16} />
            <span>{error}</span>
          </div>
        )}

        <form className="login-form" onSubmit={submit}>
          <label>
            <span>Tên đăng nhập</span>
            <input
              autoComplete="username"
              autoFocus
              maxLength={64}
              required
              value={username}
              onChange={(event) => setUsername(event.target.value)}
            />
          </label>
          <label>
            <span>Mật khẩu</span>
            <input
              autoComplete="current-password"
              required
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>
          <button className="primary-button login-submit" disabled={submitting}>
            <Icon name="lock" size={15} />
            {submitting ? 'Đang đăng nhập...' : 'Đăng nhập'}
          </button>
        </form>

        <div className="login-roles">
          <strong>Vai trò trong hệ thống</strong>
          <p>
            {Object.entries(ROLE_LABELS)
              .map(([role, label]) => `${label} (${role})`)
              .join(' · ')}
          </p>
        </div>

        <div className="login-tcp-actions" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 12 }}>
          <button
            type="button"
            className="text-button"
            onClick={() => setShowServerConfig((v) => !v)}
            aria-expanded={showServerConfig}
          >
            <Icon name="server" size={14} /> {showServerConfig ? 'Ẩn cấu hình nâng cao' : 'Cấu hình máy chủ (nâng cao)'}
          </button>
          {onRetry && (
            <button type="button" className="text-button" onClick={onRetry}>
              <Icon name="refresh" size={14} /> Kết nối lại
            </button>
          )}
        </div>

        {showServerConfig && (
          <form className="settings-server-form" onSubmit={saveApiUrl} style={{ marginTop: 10 }}>
            <label>
              <span>Máy chủ TCP (host:port)</span>
              <input
                type="text"
                required
                value={apiUrl}
                onChange={(event) => setApiUrl(event.target.value)}
                placeholder="127.0.0.1:9001"
              />
            </label>
            {apiUrlError && <p className="login-error" role="alert">{apiUrlError}</p>}
            <button type="submit" className="text-button">Lưu & kết nối</button>
          </form>
        )}
      </section>
    </main>
  );
}
