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

  const saveApiUrl = (event) => {
    event.preventDefault();
    setApiUrlError('');
    try {
      const url = new URL(apiUrl.trim());
      if (!['http:', 'https:'].includes(url.protocol) || url.pathname !== '/' || url.search || url.hash) {
        throw new Error('Nhập địa chỉ gốc HTTP(S), ví dụ http://192.168.1.10:8000');
      }
      saveApiBaseUrl(url.origin);
      window.location.reload();
    } catch (error) {
      setApiUrlError(error.message || 'Địa chỉ API không hợp lệ');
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

        <form className="settings-server-form" onSubmit={saveApiUrl}>
          <label>
            <span>Địa chỉ máy chủ API</span>
            <input
              type="url"
              required
              value={apiUrl}
              onChange={(event) => setApiUrl(event.target.value)}
              placeholder="http://192.168.1.10:8000"
            />
          </label>
          {apiUrlError && <p className="login-error" role="alert">{apiUrlError}</p>}
          <button type="submit" className="text-button">Lưu địa chỉ máy chủ</button>
        </form>

        {onRetry && (
          <button type="button" className="text-button login-retry" onClick={onRetry}>
            Thử kết nối lại
          </button>
        )}
      </section>
    </main>
  );
}
