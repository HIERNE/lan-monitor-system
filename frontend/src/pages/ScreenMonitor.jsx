import React, { useEffect, useMemo, useState } from 'react';
import { Icon } from '../components/Icons';
import ProcessManager from '../components/commands/ProcessManager';
import { useApp } from '../context/AppContext';
import {
  STATUS_ONLINE,
  downloadRemoteFile,
  formatBytes,
  getRemoteAudit,
  getRemoteFiles,
  previewRemoteFile,
  scheduleRemotePowerAction,
  startRemoteSession,
  stopRemoteSession,
} from '../services/api';

export default function ScreenMonitor() {
  const {
    clients,
    user,
    csrfToken,
    remoteFrame,
    remoteSessionClosed,
    remoteScreenError,
    settings,
    refreshAll,
  } = useApp();
  const [filterMode, setFilterMode] = useState('online');
  const [query, setQuery] = useState('');
  const [selectedClient, setSelectedClient] = useState(null);
  const [session, setSession] = useState(null);
  const [isScreenExpanded, setIsScreenExpanded] = useState(false);
  const [isNativeZoom, setIsNativeZoom] = useState(false);
  const [showToolsPanel, setShowToolsPanel] = useState(false);
  const [frameSize, setFrameSize] = useState(null);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState('');
  const [fileListing, setFileListing] = useState(null);
  const [rootIndex, setRootIndex] = useState(null);
  const [path, setPath] = useState('');
  const [preview, setPreview] = useState(null);
  const [auditEvents, setAuditEvents] = useState([]);
  const [auditError, setAuditError] = useState('');
  const [powerMessage, setPowerMessage] = useState('');
  const isAdmin = user?.role === 'admin';
  const isMacAgent = /darwin|macos|mac os/i.test(selectedClient?.os_name || '');

  const onlineClients = useMemo(
    () => clients.filter((client) => client.status === STATUS_ONLINE),
    [clients],
  );
  const visibleClients = useMemo(() => {
    const base = filterMode === 'online' ? onlineClients : clients;
    const q = query.trim().toLowerCase();
    if (!q) return base;
    return base.filter(
      (client) =>
        (client.hostname || '').toLowerCase().includes(q) ||
        (client.ip_address || '').toLowerCase().includes(q) ||
        (client.network_name || '').toLowerCase().includes(q),
    );
  }, [clients, onlineClients, filterMode, query]);

  useEffect(() => {
    if (session && remoteSessionClosed?.session_id === session.session_id) {
      setMessage(`Phiên đã đóng: ${remoteSessionClosed.reason || 'đã kết thúc'}`);
      setSession(null);
      setIsScreenExpanded(false);
      setIsNativeZoom(false);
      setShowToolsPanel(false);
      setFrameSize(null);
      setFileListing(null);
      setPreview(null);
    }
  }, [remoteSessionClosed, session]);

  useEffect(() => {
    if (!isAdmin) return;
    getRemoteAudit()
      .then(setAuditEvents)
      .catch((error) => setAuditError(error.message || 'Không thể tải nhật ký remote access'));
  }, [isAdmin, session, remoteSessionClosed]);

  const openSession = async (client) => {
    setSelectedClient(client);
    setIsScreenExpanded(false);
    setIsNativeZoom(false);
    setShowToolsPanel(false);
    setFrameSize(null);
    setLoading(true);
    setMessage('');
    setFileListing(null);
    setPreview(null);
    try {
      const active = await startRemoteSession(client.client_id, csrfToken);
      setSession(active);
      try {
        const listing = await getRemoteFiles(active.session_id);
        setFileListing(listing);
        setRootIndex(null);
        setPath('');
      } catch (error) {
        setMessage(error.message || 'Phiên đã mở nhưng không thể tải danh sách file');
      }
    } catch (error) {
      setMessage(error.message || 'Không thể mở phiên remote access');
      setSession(null);
    } finally {
      setLoading(false);
    }
  };

  const closeSession = async () => {
    if (!session) return;
    setLoading(true);
    try {
      await stopRemoteSession(session.session_id, csrfToken);
      setSession(null);
      setIsScreenExpanded(false);
      setIsNativeZoom(false);
      setShowToolsPanel(false);
      setFrameSize(null);
      setFileListing(null);
      setPreview(null);
      setMessage('Đã đóng phiên giám sát.');
    } catch (error) {
      setMessage(error.message || 'Không thể đóng phiên');
    } finally {
      setLoading(false);
    }
  };

  const loadDirectory = async (nextRoot, nextPath) => {
    if (!session) return;
    setLoading(true);
    setMessage('');
    setPreview(null);
    try {
      const result = await getRemoteFiles(session.session_id, nextRoot, nextPath);
      setFileListing(result);
      setRootIndex(nextRoot);
      setPath(nextPath);
    } catch (error) {
      setMessage(error.message || 'Không thể duyệt thư mục');
    } finally {
      setLoading(false);
    }
  };

  const handlePreview = async (entryPath) => {
    setLoading(true);
    setMessage('');
    try {
      const result = await previewRemoteFile(session.session_id, rootIndex, entryPath, csrfToken);
      setPreview(result);
    } catch (error) {
      setMessage(error.message || 'Không thể xem trước tệp này');
    } finally {
      setLoading(false);
    }
  };

  const handleDownload = async (entryPath) => {
    setLoading(true);
    setMessage('');
    try {
      const blob = await downloadRemoteFile(session.session_id, rootIndex, entryPath, csrfToken);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = entryPath.split('/').pop() || 'download';
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      setMessage(error.message || 'Không thể tải tệp');
    } finally {
      setLoading(false);
    }
  };

  const handlePowerAction = async (action) => {
    if (!session || !isAdmin) return;
    const actionLabel = action === 'shutdown' ? 'tắt máy' : 'khởi động lại';
    const delaySeconds = isMacAgent ? null : 20;
    const target = selectedClient?.hostname || session.client_id;
    const scheduleText = isMacAgent ? 'ngay sau khi macOS chấp thuận quyền' : `sau ${delaySeconds} giây`;
    const localActionText = isMacAgent
      ? 'macOS có thể yêu cầu quyền Automation tại máy Agent.'
      : 'Người tại máy có thể hủy bằng lệnh shutdown /a.';
    if (!window.confirm(
      `Xác nhận ${actionLabel} máy ${target} ${scheduleText}? ${localActionText}`,
    )) {
      return;
    }

    setLoading(true);
    setPowerMessage('');
    try {
      const { command } = await scheduleRemotePowerAction(
        session.session_id,
        action,
        csrfToken,
      );
      const commandStatus = String(command.status).toUpperCase();
      if (commandStatus === 'PENDING') {
        setPowerMessage(
          `Đã gửi lệnh ${actionLabel} tới Agent; đang chờ Agent phản hồi. ` +
          (isMacAgent
            ? 'macOS sẽ xử lý nếu quyền Automation của Agent được cấp.'
            : `Windows sẽ thực hiện sau ${delaySeconds} giây; người tại máy có thể hủy bằng shutdown /a.`),
        );
      } else if (commandStatus === 'SUCCESS') {
        setPowerMessage(
          isMacAgent
            ? `Agent đã gửi yêu cầu ${actionLabel} tới macOS. Nếu chưa thực hiện, kiểm tra quyền Automation tại máy.`
            : `Agent đã nhận lệnh ${actionLabel}; Windows sẽ thực hiện sau ${delaySeconds} giây. ` +
              'Người tại máy có thể hủy bằng shutdown /a.',
        );
      } else {
        setPowerMessage(
          `Agent không lên lịch lệnh ${actionLabel} (${commandStatus}). ` +
          (command.result_message || 'Kiểm tra trạng thái Agent và quyền điều khiển từ xa.'),
        );
      }
      getRemoteAudit()
        .then(setAuditEvents)
        .catch((error) => setAuditError(error.message || 'Không thể tải nhật ký remote access'));
    } catch (error) {
      setPowerMessage(error.message || `Không thể gửi lệnh ${actionLabel}`);
    } finally {
      setLoading(false);
    }
  };

  const frame = remoteFrame?.session_id === session?.session_id ? remoteFrame : null;

  return (
    <div className="dashboard-content page-content">
      <div className="page-intro">
        <div>
          <h2>Giám sát màn hình</h2>
          <p>Xem màn hình chỉ đọc và duyệt file được Agent cho phép.</p>
        </div>
        <div className="screen-toolbar">
          <div className="filter-group">
            <button
              type="button"
              className={`text-button ${filterMode === 'online' ? 'active' : ''}`}
              onClick={() => setFilterMode('online')}
            >
              Trực tuyến ({onlineClients.length})
            </button>
            <button
              type="button"
              className={`text-button ${filterMode === 'all' ? 'active' : ''}`}
              onClick={() => setFilterMode('all')}
            >
              Tất cả ({clients.length})
            </button>
          </div>
          <span className="secure"><Icon name="shield" size={14} /> Chỉ đọc · có nhật ký</span>
        </div>
      </div>

      {clients.length > 0 && (
        <div className="screen-search-row">
          <label className="search-box">
            <Icon name="search" size={16} />
            <input
              placeholder="Lọc theo tên máy hoặc địa chỉ IP..."
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
        </div>
      )}

      {!isAdmin && (
        <div className="panel remote-access-note">
          Quyền mở phiên màn hình và duyệt file chỉ dành cho Admin.
        </div>
      )}
      {message && <div className="api-error-banner" role="alert">{message}</div>}

      {visibleClients.length === 0 ? (
        <div className="panel empty-state">
          <p>{clients.length === 0 ? 'Chưa có thiết bị nào kết nối TCP Server.' : 'Không có thiết bị phù hợp bộ lọc.'}</p>
          <button type="button" className="primary-button" onClick={() => refreshAll(false)}>
            <Icon name="refresh" size={14} /> Làm mới danh sách
          </button>
        </div>
      ) : (
        <section className="screen-grid">
          {visibleClients.map((client) => {
            const isOnline = client.status === STATUS_ONLINE;
            const cpu = client.cpu_usage == null ? null : Math.round(client.cpu_usage);
            const overloaded =
              settings.overloadAlerts && isOnline && cpu !== null && cpu >= settings.overloadThreshold;
            return (
              <article
                key={client.client_id}
                className={`screen-card panel ${!isOnline ? 'is-offline' : ''}`}
              >
                <div className="screen-viewport">
                  <span className={`screen-badge ${isOnline ? 'live' : 'off'}`}><i></i>{isOnline ? 'ONLINE' : 'OFFLINE'}</span>
                  <span className="screen-ip-tag mono">{client.ip_address || client.client_id}</span>
                  <div className="screen-mockup">
                    <div className="mockup-main"><span>{client.os_name || 'Client Desktop'}</span></div>
                    <div className="mockup-side">
                      <div><small>RAM {client.ram_usage == null ? '—' : `${Math.round(client.ram_usage)}%`}</small></div>
                      <div><small>Disk {client.disk_usage == null ? '—' : `${Math.round(client.disk_usage)}%`}</small></div>
                    </div>
                  </div>
                </div>
                <div className="screen-card-foot">
                  <div>
                    <strong>{client.hostname}</strong>
                    <small>{client.network_name || client.os_name || client.ip_address}</small>
                  </div>
                  <span className={`cpu-chip ${overloaded ? 'warn' : ''}`}>{cpu === null ? '—' : `${cpu}% CPU`}</span>
                </div>
                <div className="remote-card-action">
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={!isAdmin || !isOnline || loading || Boolean(session)}
                    onClick={() => openSession(client)}
                  >
                    <Icon name="monitor" size={14} /> Mở phiên chỉ đọc
                  </button>
                </div>
              </article>
            );
          })}
        </section>
      )}

      {isAdmin && (
        <section className="panel remote-audit-panel">
          <div className="panel-heading">
            <div>
              <h2>Nhật ký remote access</h2>
              <p>Chỉ lưu người thao tác, Agent, hành động và metadata; không lưu nội dung file/màn hình.</p>
            </div>
          </div>
          {auditError && <p className="account-error" role="alert">{auditError}</p>}
          <div className="remote-audit-list">
            {auditEvents.length ? auditEvents.map((event) => (
              <div className="remote-audit-row" key={event.audit_id}>
                <strong>{event.action}</strong>
                <span>{event.client_id}</span>
                <span>{event.target_path || '—'}</span>
                <small>{event.outcome}{event.file_size != null ? ` · ${formatBytes(event.file_size)}` : ''}</small>
                <time>{new Date(event.occurred_at).toLocaleString()}</time>
              </div>
            )) : <p className="remote-empty">Chưa có thao tác remote access.</p>}
          </div>
        </section>
      )}

      {(session || loading && selectedClient) && (
        <div className={`modal-backdrop remote-modal-backdrop${isScreenExpanded ? ' screen-expanded-backdrop' : ''}`}>
          <section
            className={`remote-access-modal${isScreenExpanded ? ' screen-expanded' : ''}`}
            role="dialog"
            aria-modal="true"
            aria-label="Phiên giám sát Agent"
          >
            <header className="remote-access-header">
              <div>
                <span className="live-tag"><i></i> {session ? 'ĐANG GIÁM SÁT' : 'ĐANG KẾT NỐI'}</span>
                <h2>{selectedClient?.hostname || session?.client_id}</h2>
                <small>Phiên tự hết hạn sau tối đa 15 phút · Agent hiển thị chỉ báo hoạt động</small>
              </div>
              <div className="remote-header-actions">
                <button
                  type="button"
                  className={`secondary-button remote-expand-button${isNativeZoom ? ' active' : ''}`}
                  onClick={() => setIsNativeZoom((zoom) => !zoom)}
                  disabled={!frame}
                  title="Xem đúng kích thước pixel gốc 1:1 (cuộn để xem chi tiết chữ nhỏ)"
                >
                  <Icon name="search" size={14} />
                  {isNativeZoom ? 'Vừa khung' : 'Zoom 1:1'}
                </button>
                <button
                  type="button"
                  className={`secondary-button remote-expand-button${showToolsPanel ? ' active' : ''}`}
                  onClick={() => setShowToolsPanel((visible) => !visible)}
                >
                  <Icon name="cpu" size={14} />
                  {showToolsPanel ? 'Ẩn tiến trình & nguồn' : 'Tiến trình & nguồn'}
                </button>
                <button
                  type="button"
                  className="secondary-button remote-expand-button"
                  onClick={() => setIsScreenExpanded((expanded) => !expanded)}
                  aria-label={isScreenExpanded ? 'Thu nhỏ màn hình' : 'Phóng to màn hình'}
                >
                  <Icon name="monitor" size={14} />
                  {isScreenExpanded ? 'Thu nhỏ' : 'Phóng to màn hình'}
                </button>
                <button type="button" className="icon-button" onClick={closeSession} disabled={!session || loading} aria-label="Đóng phiên">
                  <Icon name="x" />
                </button>
              </div>
            </header>
            <div className="remote-access-body">
              <div className={`remote-live-view${isNativeZoom ? ' native-zoom' : ''}`}>
                {frame ? (
                  <img
                    src={`data:image/jpeg;base64,${frame.frame}`}
                    alt={`Màn hình ${selectedClient?.hostname || ''}`}
                    onLoad={(event) => {
                      const img = event.currentTarget;
                      if (img.naturalWidth && img.naturalHeight) {
                        setFrameSize({ width: img.naturalWidth, height: img.naturalHeight });
                      }
                    }}
                  />
                ) : (
                  <div className="remote-frame-empty">
                    <Icon name="monitor" size={32} />
                    <strong>{(remoteScreenError?.session_id === session?.session_id && remoteScreenError.detail)
                      || (loading ? 'Đang mở phiên...' : 'Đang chờ khung hình từ Agent')}</strong>
                    <small>Chỉ xem màn hình; không gửi thao tác chuột hoặc bàn phím.</small>
                  </div>
                )}
              </div>
              <aside className="remote-file-panel">
                <h3><Icon name="storage" size={16} /> File được cho phép</h3>
                {!fileListing ? (
                  <p className="remote-empty">Đang tải danh sách thư mục...</p>
                ) : rootIndex === null ? (
                  <div className="remote-file-list">
                    {fileListing.roots?.length ? fileListing.roots.map((root) => (
                      <button key={root.root_index} type="button" onClick={() => loadDirectory(root.root_index, '')}>
                        <Icon name="folder" size={15} /> {root.label}
                      </button>
                    )) : <p className="remote-empty">Agent chưa cấu hình thư mục chia sẻ.</p>}
                  </div>
                ) : (
                  <>
                    <div className="remote-breadcrumb">
                      <button type="button" onClick={() => loadDirectory(rootIndex, '')}>Gốc</button>
                      <span>{path || '/'}</span>
                      {path && (
                        <button
                          type="button"
                          onClick={() => loadDirectory(rootIndex, path.split('/').slice(0, -1).join('/'))}
                        >
                          Lên
                        </button>
                      )}
                    </div>
                    <div className="remote-file-list">
                      {fileListing.entries?.map((entry) => {
                        const entryPath = path ? `${path}/${entry.name}` : entry.name;
                        return (
                          <div className="remote-file-row" key={entryPath}>
                            <button
                              type="button"
                              className="remote-entry"
                              onClick={() => entry.kind === 'directory'
                                ? loadDirectory(rootIndex, entryPath)
                                : handlePreview(entryPath)}
                            >
                              <Icon name={entry.kind === 'directory' ? 'folder' : 'desktop'} size={14} />
                              <span>{entry.name}</span>
                              {entry.kind === 'file' && <small>{formatBytes(entry.size)}</small>}
                            </button>
                            {entry.kind === 'file' && (
                              <button type="button" className="remote-download" title="Tải file" onClick={() => handleDownload(entryPath)}>
                                <Icon name="download" size={14} />
                              </button>
                            )}
                          </div>
                        );
                      })}
                      {!fileListing.entries?.length && <p className="remote-empty">Thư mục trống.</p>}
                    </div>
                  </>
                )}
                {preview && (
                  <div className="remote-preview">
                    <strong>{preview.path}</strong>
                    <pre>{preview.content}</pre>
                  </div>
                )}
              </aside>
            </div>
            {showToolsPanel && isAdmin && selectedClient && (
              <div className="remote-process-panel">
                <ProcessManager client={selectedClient} csrfToken={csrfToken} />
              </div>
            )}
            {showToolsPanel && (
              <div className="remote-power-panel">
                <div>
                  <strong>Lệnh nguồn</strong>
                  <p>
                    {isMacAgent
                      ? 'Chỉ Admin · macOS có thể yêu cầu quyền Automation tại máy.'
                      : 'Chỉ Admin · cần xác nhận · Restart và Shutdown chờ 20 giây.'}
                  </p>
                </div>
                <div className="remote-power-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={!isAdmin || loading}
                    onClick={() => handlePowerAction('restart')}
                  >
                    {isMacAgent ? 'Khởi động lại Mac' : 'Khởi động lại (20 giây)'}
                  </button>
                  <button
                    type="button"
                    className="danger-button"
                    disabled={!isAdmin || loading}
                    onClick={() => handlePowerAction('shutdown')}
                  >
                    {isMacAgent ? 'Tắt máy Mac' : 'Tắt máy (20 giây)'}
                  </button>
                </div>
                {powerMessage && <p className="remote-power-message" role="status">{powerMessage}</p>}
              </div>
            )}
            <footer className="remote-access-footer">
              <span>{session ? `Hết hạn: ${new Date(session.expires_at).toLocaleTimeString()}` : 'Đang khởi tạo phiên'}</span>
              <span>
                {frame
                  ? `Cập nhật ${new Date(frame.captured_at).toLocaleTimeString()}${frameSize ? ` · ${frameSize.width}×${frameSize.height}` : ''}`
                  : 'Chưa nhận hình ảnh'}
              </span>
              <button type="button" className="stop-button" onClick={closeSession} disabled={!session || loading}>
                Đóng phiên
              </button>
            </footer>
          </section>
        </div>
      )}
    </div>
  );
}
