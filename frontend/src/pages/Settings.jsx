import React, { useState } from 'react';
import { Icon } from '../components/Icons';
import { API_BASE_URL, getApiBaseUrl, saveApiBaseUrl } from '../services/api';

export default function Settings() {
  const [serverUrl, setServerUrl] = useState(getApiBaseUrl());
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);

  const save = (event) => {
    event.preventDefault();
    setError('');
    setSaved(false);
    try {
      const url = new URL(serverUrl.trim());
      if (!['http:', 'https:'].includes(url.protocol) || url.pathname !== '/' || url.search || url.hash) {
        throw new Error('Nhập địa chỉ gốc HTTP(S), ví dụ http://192.168.1.10:8000');
      }
      saveApiBaseUrl(url.origin);
      setServerUrl(url.origin);
      setSaved(true);
      window.setTimeout(() => window.location.reload(), 500);
    } catch (err) {
      setError(err.message || 'Địa chỉ máy chủ không hợp lệ');
    }
  };

  const reset = () => {
    saveApiBaseUrl(API_BASE_URL);
    setServerUrl(API_BASE_URL);
    window.location.reload();
  };

  return (
    <div className="dashboard-content page-content">
      <div className="page-intro">
        <div>
          <h2>Cấu hình máy chủ</h2>
          <p>Chọn backend API mà dashboard desktop/web sẽ kết nối.</p>
        </div>
      </div>
      <section className="panel settings-server-panel">
        <div className="panel-heading">
          <div>
            <h2>Địa chỉ LAN Monitor API</h2>
            <p>WebSocket sẽ tự dùng cùng máy chủ với đường dẫn /ws.</p>
          </div>
          <Icon name="server" size={20} />
        </div>
        <form onSubmit={save} className="settings-server-form">
          <label>
            <span>URL gốc của API</span>
            <input
              className="param-input"
              type="url"
              required
              value={serverUrl}
              onChange={(event) => setServerUrl(event.target.value)}
              placeholder="http://192.168.1.10:8000"
            />
          </label>
          <div className="settings-server-actions">
            <button type="submit" className="primary-button">
              <Icon name="check" size={14} /> Lưu và kết nối lại
            </button>
            <button type="button" className="secondary-button" onClick={reset}>
              Dùng mặc định ({API_BASE_URL})
            </button>
          </div>
        </form>
        {error && <p className="process-error" role="alert">{error}</p>}
        {saved && <p className="process-notice" role="status">Đã lưu địa chỉ máy chủ; đang tải lại ứng dụng.</p>}
        <p className="process-notice">
          Trạng thái cấu hình hiện tại: <strong>{getApiBaseUrl()}</strong>
        </p>
      </section>
      <section className="panel settings-server-panel">
        <h2>Bảo mật</h2>
        <p>Chỉ kết nối tới server trong mạng bạn được phép quản trị. Không gửi token qua HTTP trên mạng công cộng.</p>
        <p>Tiến trình chỉ được liệt kê/kết thúc khi có process-control token hợp lệ; Agent không thực thi lệnh shell.</p>
      </section>
    </div>
  );
}
