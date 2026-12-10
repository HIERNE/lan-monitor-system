import React, { useState } from 'react';
import { Icon } from '../Icons';
import { executeProcessCommand, COMMAND_TYPES, STATUS_ONLINE } from '../../services/api';

export default function ProcessManager({ client, csrfToken }) {
  const [processes, setProcesses] = useState([]);
  const [selectedAppKey, setSelectedAppKey] = useState('');
  const [search, setSearch] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [hasLoaded, setHasLoaded] = useState(false);
  const online = client?.status === STATUS_ONLINE;
  const normalizedSearch = search.trim().toLowerCase();
  const appGroups = Array.from(processes.reduce((groups, process) => {
    const key = process.name.toLowerCase();
    const group = groups.get(key) || {
      key,
      name: process.name,
      pids: [],
      windowTitles: [],
    };
    group.pids.push(process.pid);
    if (process.window_title && !group.windowTitles.includes(process.window_title)) {
      group.windowTitles.push(process.window_title);
    }
    groups.set(key, group);
    return groups;
  }, new Map()).values());
  const filteredApps = appGroups.filter((app) => (
    `${app.name} ${app.windowTitles.join(' ')} ${app.pids.join(' ')}`
      .toLowerCase()
      .includes(normalizedSearch)
  ));
  const selected = filteredApps.find((app) => app.key === selectedAppKey);

  const getErrorMessage = (err, fallback) => {
    const message = err?.message || '';
    if (message.toLowerCase().includes('process control token không hợp lệ')) {
      return 'API Server đang chạy bản cũ; cập nhật backend và khởi động lại API để bỏ yêu cầu nhập token trên giao diện.';
    }
    if (message.toLowerCase().includes('process control chưa được bật')) {
      return 'Quản lý tiến trình chưa được bật trên Server. Cấu hình PROCESS_CONTROL_TOKEN trong .env Server rồi khởi động lại API; không nhập token ở giao diện.';
    }
    return message || fallback;
  };

  const loadProcesses = async () => {
    if (!online || busy) return;
    setBusy(true);
    setError('');
    setNotice('');
    setHasLoaded(false);
    try {
      const { result } = await executeProcessCommand(
        client.client_id,
        COMMAND_TYPES.LIST_PROCESSES,
        {},
        csrfToken
      );
      if (!Array.isArray(result.processes)) {
        throw new Error('Agent không trả về danh sách tiến trình');
      }
      setProcesses(result.processes);
      setSelectedAppKey('');
      setSearch('');
      setHasLoaded(true);
      const applicationCount = new Set(result.processes.map((process) => process.name.toLowerCase())).size;
      setNotice(`Đã tải ${applicationCount} ứng dụng đang mở trên Agent`);
    } catch (err) {
      setError(getErrorMessage(err, 'Không thể tải danh sách tiến trình'));
    } finally {
      setBusy(false);
    }
  };

  const terminateSelected = async () => {
    if (!selected || !online || busy) return;
    const pidSummary = selected.pids.slice(0, 8).join(', ');
    const morePids = selected.pids.length > 8 ? ', ...' : '';
    const confirmed = window.confirm(
      `Kết thúc ứng dụng ${selected.name} gồm ${selected.pids.length} PID ` +
      `(${pidSummary}${morePids}) trên ${client.hostname}?`
    );
    if (!confirmed) return;

    setBusy(true);
    setError('');
    setNotice('');
    try {
      const { result } = await executeProcessCommand(
        client.client_id,
        COMMAND_TYPES.TERMINATE_PROCESS_GROUP,
        { pids: selected.pids, process_name: selected.name },
        csrfToken
      );
      setNotice(result.message || 'Đã kết thúc tiến trình');
      await loadAfterTermination();
    } catch (err) {
      setError(getErrorMessage(err, 'Không thể kết thúc tiến trình'));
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
        csrfToken
      );
      setProcesses(Array.isArray(result.processes) ? result.processes : []);
      setSelectedAppKey('');
      setSearch('');
      setHasLoaded(true);
    } catch (err) {
      setError(getErrorMessage(err, 'Đã gửi lệnh nhưng không thể tải lại danh sách'));
    }
  };

  return (
    <section className="panel process-manager">
      <div className="panel-heading">
        <div>
          <h2>Quản lý tiến trình (Task Kill) · {client.hostname}</h2>
          <p>Gom PID theo ứng dụng; kết thúc sẽ dừng các PID cùng tên sau khi xác nhận.</p>
        </div>
        <span className="secure"><Icon name="shield" size={14} /> Chỉ Admin</span>
      </div>

      <div className="process-controls">
        <button className="secondary-button" disabled={!online || busy} onClick={loadProcesses}>
          <Icon name="refresh" size={14} /> {busy ? 'Đang xử lý...' : 'Tải ứng dụng đang mở'}
        </button>
        {processes.length > 0 && (
          <label className="process-search">
            <span>Tìm nhanh ứng dụng</span>
            <input
              type="search"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setSelectedAppKey('');
              }}
              placeholder="Tên ứng dụng, cửa sổ hoặc PID"
              disabled={busy}
            />
          </label>
        )}
      </div>

      {filteredApps.length > 0 && (
        <div className="process-controls">
          <label>
            <span>Ứng dụng phù hợp ({filteredApps.length})</span>
            <select value={selectedAppKey} onChange={(event) => setSelectedAppKey(event.target.value)} disabled={busy}>
              <option value="">Chọn ứng dụng</option>
              {filteredApps.map((app) => (
                <option key={app.key} value={app.key}>
                  {app.windowTitles[0] || app.name} · {app.name} · {app.pids.length} PID
                </option>
              ))}
            </select>
          </label>
          <button
            className="danger-button"
            disabled={!online || busy || !selected || selected.pids.length > 64}
            onClick={terminateSelected}
          >
            {selected ? 'Kết thúc ứng dụng đã chọn' : 'Chọn ứng dụng trước'}
          </button>
        </div>
      )}

      {selected && selected.pids.length > 64 && (
        <p className="process-error" role="alert">Ứng dụng có hơn 64 PID; không thể kết thúc nhóm này vì giới hạn an toàn.</p>
      )}
      {hasLoaded && processes.length > 0 && filteredApps.length === 0 && (
        <p className="process-notice">Không tìm thấy ứng dụng khớp với từ khóa.</p>
      )}
      {hasLoaded && processes.length === 0 && (
        <p className="process-notice">Không tìm thấy ứng dụng có cửa sổ đang mở trên Agent.</p>
      )}
      {notice && <p className="process-notice" role="status">{notice}</p>}
      {error && <p className="process-error" role="alert">{error}</p>}
      {!online && <p className="process-notice">Agent đang Offline.</p>}
    </section>
  );
}
