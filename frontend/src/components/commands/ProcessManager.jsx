import React, { useState } from 'react';
import { Icon } from '../Icons';
import { executeProcessCommand, COMMAND_TYPES, STATUS_ONLINE } from '../../services/api';

const TOKEN_KEY = 'lan-monitor.process-control-token';

export default function ProcessManager({ client, csrfToken }) {
  const [token, setToken] = useState(() => window.sessionStorage.getItem(TOKEN_KEY) || '');
  const [processes, setProcesses] = useState([]);
  const [selectedPid, setSelectedPid] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const online = client?.status === STATUS_ONLINE;
  const selected = processes.find((process) => process.pid === Number(selectedPid));

  const loadProcesses = async () => {
    if (!online || busy) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      window.sessionStorage.setItem(TOKEN_KEY, token);
      const { result } = await executeProcessCommand(
        client.client_id,
        COMMAND_TYPES.LIST_PROCESSES,
        {},
        token,
        csrfToken
      );
      if (!Array.isArray(result.processes)) {
        throw new Error('Agent không trả về danh sách tiến trình');
      }
      setProcesses(result.processes);
      setSelectedPid('');
      setNotice(`Đã tải ${result.processes.length} tiến trình của người dùng Agent`);
    } catch (err) {
      setError(err.message || 'Không thể tải danh sách tiến trình');
    } finally {
      setBusy(false);
    }
  };

  const terminateSelected = async () => {
    if (!selected || !online || busy) return;
    const confirmed = window.confirm(
      `Kết thúc ${selected.name} (PID ${selected.pid}) trên ${client.hostname}?`
    );
    if (!confirmed) return;

    setBusy(true);
    setError('');
    setNotice('');
    try {
      const { result } = await executeProcessCommand(
        client.client_id,
        COMMAND_TYPES.TERMINATE_PROCESS,
        { pid: selected.pid, process_name: selected.name },
        token,
        csrfToken
      );
      setNotice(result.message || 'Đã kết thúc tiến trình');
      await loadAfterTermination();
    } catch (err) {
      setError(err.message || 'Không thể kết thúc tiến trình');
    } finally {
      setBusy(false);
    }
  };

  const loadAfterTermination = async () => {
    try {
      const { result } = await executeProcessCommand(
        client.client_id,
        COMMAND_TYPES.LIST_PROCESSES,
        {},
        token,
        csrfToken
      );
      setProcesses(Array.isArray(result.processes) ? result.processes : []);
      setSelectedPid('');
    } catch (err) {
      setError(err.message || 'Đã gửi lệnh nhưng không thể tải lại danh sách');
    }
  };

  return (
    <section className="panel process-manager">
      <div className="panel-heading">
        <div>
          <h2>Quản lý tiến trình · {client.hostname}</h2>
          <p>Chỉ liệt kê tiến trình cùng người dùng với Agent; không tác động tiến trình hệ thống.</p>
        </div>
        <span className="secure"><Icon name="shield" size={14} /> Cần token quản trị</span>
      </div>

      <div className="process-controls">
        <label>
          <span>Process-control token</span>
          <input
            type="password"
            autoComplete="off"
            minLength={32}
            value={token}
            onChange={(event) => setToken(event.target.value)}
            placeholder="Token đã cấu hình trên máy chủ (tối thiểu 32 ký tự)"
            disabled={busy}
          />
        </label>
        <button className="secondary-button" disabled={!online || busy || token.length < 32} onClick={loadProcesses}>
          <Icon name="refresh" size={14} /> {busy ? 'Đang xử lý...' : 'Tải tiến trình'}
        </button>
      </div>

      {processes.length > 0 && (
        <div className="process-controls">
          <label>
            <span>Tiến trình (PID · tên · trạng thái)</span>
            <select value={selectedPid} onChange={(event) => setSelectedPid(event.target.value)} disabled={busy}>
              <option value="">Chọn tiến trình</option>
              {processes.map((process) => (
                <option key={process.pid} value={process.pid}>
                  {process.pid} · {process.name} · {process.status}
                </option>
              ))}
            </select>
          </label>
          <button className="danger-button" disabled={!online || busy || !selected} onClick={terminateSelected}>
            Kết thúc tiến trình
          </button>
        </div>
      )}

      {notice && <p className="process-notice" role="status">{notice}</p>}
      {error && <p className="process-error" role="alert">{error}</p>}
      {!online && <p className="process-notice">Agent đang Offline.</p>}
    </section>
  );
}
