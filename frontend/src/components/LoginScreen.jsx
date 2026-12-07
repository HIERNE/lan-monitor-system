import React, { useState } from 'react';
import { Brand, Icon } from './Icons';

const ROLE_LABELS = {
  admin: 'Quản trị viên',
  operator: 'Người vận hành',
  viewer: 'Chỉ xem',
};

export default function LoginScreen({ onLogin, error, onRetry }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);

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

        {onRetry && (
          <button type="button" className="text-button login-retry" onClick={onRetry}>
            Thử kết nối lại
          </button>
        )}
      </section>
    </main>
  );
}
