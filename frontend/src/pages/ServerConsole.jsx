import React, { useEffect, useMemo, useState } from 'react';
import { Brand, Icon } from '../components/Icons';
import { useApp } from '../context/AppContext';
import { STATUS_ONLINE, formatRelativeTime } from '../services/api';

function ServerGauge({ label, value, detail, color }) {
  const safeVal = Math.min(100, Math.max(0, Math.round(Number(value) || 0)));
  return (
    <div>
      <div className={`server-ring ${color}`} style={{ '--value': `${safeVal * 3.6}deg` }}>
        <span>
          {safeVal}
          <small>%</small>
        </span>
      </div>
      <strong>{label}</strong>
      <small>{detail}</small>
    </div>
  );
}

const THROUGHPUT_BARS = [
  28, 42, 35, 52, 45, 66, 58, 73, 62, 86, 71, 79, 68, 91, 76, 82, 72, 88, 79, 94, 81, 85, 74, 89, 78, 84, 76, 83,
];

export default function ServerConsole() {
  const {
    clients,
    commands,
    events,
    health,
    setActivePage,
    refreshAll,
    notify,
    user,
  } = useApp();

  const [activeNav, setActiveNav] = useState('overview');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [running, setRunning] = useState(true);
  const [connSearch, setConnSearch] = useState('');
  const [clock, setClock] = useState(() =>
    new Date().toLocaleTimeString('vi-VN', { hour12: false })
  );

  const [config, setConfig] = useState({
    maxConnections: '250',
    timeoutSeconds: '30',
    autoAccept: true,
    bufferSize: '8192',
    heartbeatInterval: '5',
    validateSchema: true,
    requireToken: true,
    encryptMessages: true,
    logRetentionDays: '30',
    verboseLogging: true,
  });

  useEffect(() => {
    const timer = window.setInterval(() => {
      setClock(new Date().toLocaleTimeString('vi-VN', { hour12: false }));
    }, 1000);
    return () => window.clearInterval(timer);
  }, []);

  const pageTitles = {
    overview: 'Tổng quan Server Core',
    connections: 'Kết nối Client',
    pipeline: 'Luồng xử lý dữ liệu',
    commands: 'Điều phối lệnh',
    configuration: 'Cấu hình máy chủ',
  };

  const navigate = (page) => {
    setActiveNav(page);
    setMobileNavOpen(false);
  };

  const onlineClients = useMemo(
    () => clients.filter((c) => c.status === STATUS_ONLINE),
    [clients]
  );

  const filteredConnections = useMemo(() => {
    const q = connSearch.trim().toLowerCase();
    if (!q) return clients;
    return clients.filter(
      (c) =>
        (c.hostname || '').toLowerCase().includes(q) ||
        (c.client_id || '').toLowerCase().includes(q) ||
        (c.ip_address || '').toLowerCase().includes(q)
    );
  }, [clients, connSearch]);

  const pendingCommands = useMemo(
    () => commands.filter((c) => ['PENDING', 'SENT', 'RUNNING'].includes(String(c.status).toUpperCase())),
    [commands]
  );

  const completedCommands = useMemo(
    () => commands.filter((c) => ['SUCCESS', 'COMPLETED'].includes(String(c.status).toUpperCase())),
    [commands]
  );

  const failedCommands = useMemo(
    () => commands.filter((c) => ['FAILED', 'ERROR', 'REJECTED', 'TIMEOUT'].includes(String(c.status).toUpperCase())),
    [commands]
  );

  const hostById = useMemo(() => {
    const map = {};
    for (const c of clients) map[c.client_id] = c.hostname;
    return map;
  }, [clients]);

  const avgCpu = useMemo(() => {
    if (!onlineClients.length) return 0;
    return Math.round(
      onlineClients.reduce((sum, c) => sum + (Number(c.cpu_usage) || 0), 0) / onlineClients.length
    );
  }, [onlineClients]);

  const avgRam = useMemo(() => {
    if (!onlineClients.length) return 0;
    return Math.round(
      onlineClients.reduce((sum, c) => sum + (Number(c.ram_usage) || 0), 0) / onlineClients.length
    );
  }, [onlineClients]);

  const avgDisk = useMemo(() => {
    if (!onlineClients.length) return 0;
    return Math.round(
      onlineClients.reduce((sum, c) => sum + (Number(c.disk_usage) || 0), 0) / onlineClients.length
    );
  }, [onlineClients]);

  const streamEvents = useMemo(() => {
    if (events.length > 0) {
      return events.slice(0, 6).map((ev) => ({
        id: ev.id,
        time: new Date(ev.timestamp).toLocaleTimeString('vi-VN', { hour12: false }),
        type: (ev.type || 'EVENT').toUpperCase().slice(0, 9),
        text: ev.message || ev.title || 'Sự kiện hệ thống',
        tone:
          ev.tone === 'red'
            ? 'amber'
            : ev.tone === 'green'
              ? 'green'
              : ev.tone === 'amber'
                ? 'amber'
                : 'blue',
      }));
    }
    return [
      {
        id: 'boot-1',
        time: clock,
        type: 'LISTEN',
        text: `TCP Socket Listener đang lắng nghe trên cổng ${health?.tcp_port || 9000}`,
        tone: 'green',
      },
      {
        id: 'boot-2',
        time: clock,
        type: 'HEALTH',
        text: `Cơ sở dữ liệu MySQL: ${health?.database ? 'Kết nối ổn định' : 'Đang kiểm tra'}`,
        tone: 'blue',
      },
    ];
  }, [events, health, clock]);

  const tcpPort = health?.tcp_port || 9000;
  const dbOk = health?.database !== false;

  const commandTone = (status) => {
    const s = String(status).toUpperCase();
    if (s === 'SUCCESS' || s === 'COMPLETED') return { tone: 'completed', label: 'Đã hoàn tất' };
    if (s === 'TIMEOUT') return { tone: 'failed', label: 'Hết thời gian' };
    if (s === 'FAILED' || s === 'ERROR' || s === 'REJECTED') return { tone: 'failed', label: 'Thất bại' };
    if (s === 'SENT' || s === 'RUNNING') return { tone: 'processing', label: 'Đang thực thi' };
    return { tone: 'waiting', label: 'Chờ phản hồi' };
  };

  return (
    <div className="server-shell">
      <aside className={`server-sidebar ${mobileNavOpen ? 'mobile-open' : ''}`}>
        <div>
          <Brand />
          <div className="server-edition">
            <span></span> SERVER CORE <b>v2.4</b>
          </div>
        </div>

        <nav className="nav-list" aria-label="Điều hướng Server">
          <button
            type="button"
            className={`nav-item ${activeNav === 'overview' ? 'active' : ''}`}
            onClick={() => navigate('overview')}
          >
            <Icon name="grid" />
            <span>Tổng quan</span>
          </button>
          <button
            type="button"
            className={`nav-item ${activeNav === 'connections' ? 'active' : ''}`}
            onClick={() => navigate('connections')}
          >
            <Icon name="wifi" />
            <span>Kết nối Client</span>
            <b>{onlineClients.length}</b>
          </button>
          <button
            type="button"
            className={`nav-item ${activeNav === 'pipeline' ? 'active' : ''}`}
            onClick={() => navigate('pipeline')}
          >
            <Icon name="activity" />
            <span>Luồng dữ liệu</span>
          </button>
          <button
            type="button"
            className={`nav-item ${activeNav === 'commands' ? 'active' : ''}`}
            onClick={() => navigate('commands')}
          >
            <Icon name="terminal" />
            <span>Điều phối lệnh</span>
            <b>{pendingCommands.length}</b>
          </button>
          <button
            type="button"
            className={`nav-item ${activeNav === 'configuration' ? 'active' : ''}`}
            onClick={() => navigate('configuration')}
          >
            <Icon name="settings" />
            <span>Cấu hình Server</span>
          </button>
        </nav>

        <div className="server-health">
          <div>
            <span className={running && dbOk ? '' : 'off'}></span>
            <strong>{running ? 'Dịch vụ đang chạy' : 'Dịch vụ tạm dừng'}</strong>
          </div>
          <p>
            TCP :{tcpPort} · WS {health?.websocket_clients ?? 0} client
          </p>
        </div>

        <div className="sidebar-bottom server-switches">
          <button type="button" className="switch-view" onClick={() => setActivePage('dashboard')}>
            <Icon name="grid" />
            <span>
              <small>Chuyển giao diện</small>Admin Dashboard
            </span>
            <Icon name="chevron" size={16} />
          </button>
          <button
            type="button"
            className="server-client-link"
            onClick={() => setActivePage('clientAgent')}
          >
            <Icon name="desktop" size={15} /> Xem Client Agent
          </button>
          <div className="admin-profile">
            <div className="avatar server-avatar">
              {(user?.username || 'SV').slice(0, 2).toUpperCase()}
            </div>
            <span>
              <strong>Máy chủ trung tâm</strong>
              <small>PORT {tcpPort} · {user?.role || 'admin'}</small>
            </span>
            <span className="server-live-dot"></span>
          </div>
        </div>
      </aside>

      <main className="server-main">
        <header className="server-topbar">
          <button
            type="button"
            className="mobile-menu"
            aria-label="Mở menu"
            onClick={() => setMobileNavOpen(true)}
          >
            <Icon name="menu" />
          </button>
          <div className="server-heading">
            <p className="eyebrow">NETWATCH INFRASTRUCTURE</p>
            <h1>{pageTitles[activeNav]}</h1>
          </div>
          <div className="top-actions">
            <span className="server-clock">
              <Icon name="clock" size={14} /> {clock}
            </span>
            <div className={`system-ok ${running ? '' : 'server-stopped'}`}>
              <span></span> {running ? `TCP Listener :${tcpPort}` : 'TCP Listener đã dừng'}
            </div>
            <button
              type="button"
              className="icon-button"
              aria-label="Làm mới"
              onClick={() => {
                refreshAll(false);
                notify('Đã đồng bộ trạng thái Server Core');
              }}
            >
              <Icon name="refresh" />
            </button>
          </div>
        </header>

        {activeNav === 'overview' && (
          <div className="server-content">
            <section className="server-hero">
              <div>
                <span className={`server-state ${running ? '' : 'offline'}`}>
                  <i></i>
                  {running ? 'OPERATIONAL' : 'STOPPED'}
                </span>
                <h2>
                  {running
                    ? 'Server Core đang vận hành ổn định'
                    : 'Server Core đang ở chế độ tạm dừng'}
                </h2>
                <p>
                  Tiếp nhận, xác thực và điều phối dữ liệu Client trong mạng LAN qua cổng TCP{' '}
                  {tcpPort}.
                </p>
              </div>
              <div className="server-hero-actions">
                <button
                  type="button"
                  className="server-outline-button"
                  onClick={() => {
                    refreshAll(false);
                    notify(`Kiểm tra sức khỏe: DB ${dbOk ? 'OK' : 'Lỗi'}, TCP :${tcpPort}`);
                  }}
                >
                  <Icon name="activity" size={16} /> Kiểm tra sức khỏe
                </button>
                <button
                  type="button"
                  className={running ? 'server-stop-button' : 'server-start-button'}
                  disabled
                  title="Khởi động/dừng Server phải thực hiện bằng terminal"
                  onClick={() => {
                    notify('Quản lý vòng đời Server tại terminal; nút này không dừng tiến trình thật');
                  }}
                >
                  <Icon name="power" size={16} /> {running ? 'Server đang chạy' : 'Server tạm dừng'}
                </button>
              </div>
            </section>

            <section className="server-stat-grid">
              <article>
                <span className="server-metric-icon blue">
                  <Icon name="wifi" />
                </span>
                <div>
                  <p>Kết nối hiện tại</p>
                  <strong>
                    {onlineClients.length} <small>/ {config.maxConnections}</small>
                  </strong>
                  <em>{clients.length} thiết bị đã đăng ký</em>
                </div>
              </article>
              <article>
                <span className="server-metric-icon violet">
                  <Icon name="activity" />
                </span>
                <div>
                  <p>Phiên WebSocket</p>
                  <strong>{health?.websocket_clients ?? 0}</strong>
                  <em>Đang đồng bộ real-time</em>
                </div>
              </article>
              <article>
                <span className="server-metric-icon cyan">
                  <Icon name="terminal" />
                </span>
                <div>
                  <p>Tổng lệnh điều phối</p>
                  <strong>{commands.length}</strong>
                  <em>{pendingCommands.length} đang chờ xử lý</em>
                </div>
              </article>
              <article>
                <span className="server-metric-icon green">
                  <Icon name="shield" />
                </span>
                <div>
                  <p>Cơ sở dữ liệu</p>
                  <strong>{dbOk ? '100' : '0'}<small>%</small></strong>
                  <em>{dbOk ? 'MySQL kết nối ổn định' : 'Mất kết nối MySQL'}</em>
                </div>
              </article>
            </section>

            <section className="server-dashboard-grid">
              <div className="server-panel service-panel">
                <div className="server-panel-head">
                  <div>
                    <span className="section-kicker">SERVICE HEALTH</span>
                    <h3>Tình trạng dịch vụ</h3>
                  </div>
                  <span className="live-refresh">
                    <i></i> LIVE
                  </span>
                </div>
                {[
                  {
                    icon: 'wifi',
                    name: 'TCP Socket Listener',
                    detail: `Lắng nghe kết nối nội bộ cổng ${tcpPort}`,
                    value: `:${tcpPort}`,
                    port: running ? 'ACTIVE' : 'PAUSED',
                  },
                  {
                    icon: 'shield',
                    name: 'Client Authentication',
                    detail: 'Xác thực token và thiết bị',
                    value: `${onlineClients.length} online`,
                    port: 'HEALTHY',
                  },
                  {
                    icon: 'activity',
                    name: 'Message Processor',
                    detail: 'Buffer, phân tách và parse JSON',
                    value: `${events.length} ev`,
                    port: 'NORMAL',
                  },
                  {
                    icon: 'terminal',
                    name: 'Command Dispatcher',
                    detail: 'Điều phối lệnh đến Client',
                    value: `${pendingCommands.length} lệnh`,
                    port: pendingCommands.length > 0 ? 'QUEUED' : 'IDLE',
                  },
                ].map((service) => (
                  <div className="service-row" key={service.name}>
                    <span className="service-icon">
                      <Icon name={service.icon} size={17} />
                    </span>
                    <div>
                      <strong>{service.name}</strong>
                      <small>{service.detail}</small>
                    </div>
                    <span className="service-value">{service.value}</span>
                    <span className="service-badge">{service.port}</span>
                  </div>
                ))}
              </div>

              <div className="server-panel node-panel">
                <div className="server-panel-head">
                  <div>
                    <span className="section-kicker">CLUSTER TELEMETRY</span>
                    <h3>Tải trung bình mạng LAN</h3>
                  </div>
                  <button
                    type="button"
                    className="more-button"
                    onClick={() => navigate('connections')}
                    aria-label="Xem kết nối"
                  >
                    •••
                  </button>
                </div>
                <div className="host-gauges">
                  <ServerGauge
                    label="CPU"
                    value={avgCpu}
                    detail={`${onlineClients.length} máy online`}
                    color="blue"
                  />
                  <ServerGauge
                    label="RAM"
                    value={avgRam}
                    detail="Trung bình cụm"
                    color="violet"
                  />
                  <ServerGauge
                    label="DISK"
                    value={avgDisk}
                    detail="Dung lượng sử dụng"
                    color="cyan"
                  />
                </div>
                <div className="node-details">
                  <div>
                    <span>API STATUS</span>
                    <strong>{health?.status?.toUpperCase() || 'OK'}</strong>
                  </div>
                  <div>
                    <span>TCP PORT</span>
                    <strong>{tcpPort}</strong>
                  </div>
                  <div>
                    <span>DATABASE</span>
                    <strong>{dbOk ? 'MySQL Connected' : 'Disconnected'}</strong>
                  </div>
                  <div>
                    <span>WEBSOCKET</span>
                    <strong>{health?.websocket_clients ?? 0} active</strong>
                  </div>
                </div>
              </div>

              <div className="server-panel events-panel">
                <div className="server-panel-head">
                  <div>
                    <span className="section-kicker">REAL-TIME STREAM</span>
                    <h3>Nhật ký hệ thống trực tiếp</h3>
                  </div>
                  <button
                    type="button"
                    className="server-text-button"
                    onClick={() => navigate('pipeline')}
                  >
                    Xem tất cả <Icon name="chevron" size={13} />
                  </button>
                </div>
                <div className="event-stream">
                  {streamEvents.map((event) => (
                    <div className="server-event" key={event.id}>
                      <time>{event.time}</time>
                      <span className={`event-type ${event.tone}`}>{event.type}</span>
                      <p>{event.text}</p>
                      <i></i>
                    </div>
                  ))}
                </div>
              </div>

              <div className="server-panel throughput-panel">
                <div className="server-panel-head">
                  <div>
                    <span className="section-kicker">THROUGHPUT</span>
                    <h3>Lưu lượng 60 phút</h3>
                  </div>
                  <span className="throughput-total">
                    {onlineClients.length * 12} <small>msg/phút</small>
                  </span>
                </div>
                <div className="chart-wrap">
                  <div className="chart-y">
                    <span>3K</span>
                    <span>2K</span>
                    <span>1K</span>
                    <span>0</span>
                  </div>
                  <div className="bar-chart">
                    {THROUGHPUT_BARS.map((height, index) => (
                      <i key={index} style={{ height: `${height}%` }}></i>
                    ))}
                  </div>
                </div>
                <div className="chart-labels">
                  <span>-60m</span>
                  <span>-45m</span>
                  <span>-30m</span>
                  <span>-15m</span>
                  <span>Hiện tại</span>
                </div>
              </div>
            </section>
          </div>
        )}

        {activeNav === 'connections' && (
          <div className="server-content page-content">
            <div className="page-intro">
              <div>
                <h2>Phiên kết nối đang hoạt động</h2>
                <p>Theo dõi socket, xác thực và heartbeat của từng Client.</p>
              </div>
              <button
                type="button"
                className="server-primary-button"
                onClick={() => {
                  refreshAll(false);
                  notify('Danh sách kết nối đã được làm mới');
                }}
              >
                <Icon name="refresh" size={15} /> Làm mới kết nối
              </button>
            </div>
            <section className="server-panel server-table-panel">
              <div className="table-tools">
                <label className="search-box">
                  <Icon name="search" size={17} />
                  <input
                    value={connSearch}
                    onChange={(e) => setConnSearch(e.target.value)}
                    placeholder="Tìm Client, IP hoặc ID..."
                  />
                </label>
                <div className="filter-chip">
                  <span></span> {onlineClients.length} phiên hoạt động
                </div>
              </div>
              <div className="server-connection-table">
                <div className="connection-row connection-head">
                  <span>Client</span>
                  <span>Client ID</span>
                  <span>Địa chỉ IP</span>
                  <span>Heartbeat</span>
                  <span>CPU / RAM</span>
                  <span>Trạng thái</span>
                </div>
                {filteredConnections.map((client) => {
                  const isOnline = client.status === STATUS_ONLINE;
                  return (
                    <div className="connection-row" key={client.client_id}>
                      <div className="table-device">
                        <span className={`device-symbol ${isOnline ? 'online' : 'offline'}`}>
                          <Icon name="desktop" size={17} />
                        </span>
                        <span>
                          <strong>{client.hostname}</strong>
                          <small>{client.os_name || 'Desktop OS'}</small>
                        </span>
                      </div>
                      <span className="mono">{client.client_id}</span>
                      <span className="mono">{client.ip_address || '—'}</span>
                      <span>{formatRelativeTime(client.last_seen || client.collected_at)}</span>
                      <strong className={isOnline ? 'latency-ok' : 'latency-warn'}>
                        {client.cpu_usage ?? 0}% / {client.ram_usage ?? 0}%
                      </strong>
                      <span className="service-badge">
                        {isOnline ? 'AUTHENTICATED' : 'OFFLINE'}
                      </span>
                    </div>
                  );
                })}
                {filteredConnections.length === 0 && (
                  <div className="empty-process">Không tìm thấy kết nối phù hợp.</div>
                )}
              </div>
            </section>
          </div>
        )}

        {activeNav === 'pipeline' && (
          <div className="server-content page-content">
            <div className="page-intro">
              <div>
                <h2>Luồng tiếp nhận và xử lý dữ liệu</h2>
                <p>TCP/TLS xử lý điều khiển và telemetry; UDP truyền riêng các frame màn hình trực tiếp.</p>
              </div>
              <span className="live-refresh">
                <i></i> ĐANG XỬ LÝ
              </span>
            </div>
            <section className="transport-lanes" aria-label="Kênh truyền TCP và UDP">
              <article className="transport-lane tcp">
                <span className="transport-protocol">TCP / TLS</span>
                <strong>Điều khiển và dữ liệu cần tin cậy</strong>
                <p>Đăng nhập, lệnh, telemetry, trạng thái phiên và file · Agent :9000 · Admin :9001</p>
              </article>
              <article className="transport-lane udp">
                <span className="transport-protocol">UDP · AES-GCM xác thực/mã hóa</span>
                <strong>Hình ảnh màn hình thời gian thực</strong>
                <p>JPEG chia datagram, ghép theo phiên/thứ tự frame · Server UDP :9002</p>
              </article>
            </section>
            <section className="pipeline-flow">
              {[
                {
                  icon: 'wifi',
                  step: '01',
                  name: 'TCP Receive',
                  detail: `Nhận byte stream từ Client (:${tcpPort})`,
                  metric: `${onlineClients.length} sockets`,
                },
                {
                  icon: 'monitor',
                  step: 'UDP',
                  name: 'Screen UDP',
                  detail: 'Nhận frame AES-GCM đã chia mảnh',
                  metric: 'UDP :9002',
                },
                {
                  icon: 'storage',
                  step: '02',
                  name: 'Buffer Queue',
                  detail: 'Đưa dữ liệu vào vùng đệm',
                  metric: `${config.bufferSize} B`,
                },
                {
                  icon: 'activity',
                  step: '03',
                  name: 'Message Split',
                  detail: 'Tách ký tự phân cách JSON',
                  metric: 'UTF-8',
                },
                {
                  icon: 'terminal',
                  step: '04',
                  name: 'JSON Parser',
                  detail: 'Parse và kiểm tra schema',
                  metric: '100%',
                },
                {
                  icon: 'refresh',
                  step: '05',
                  name: 'State Update',
                  detail: 'Cập nhật MySQL & WebSocket',
                  metric: 'Real-time',
                },
              ].map((item) => (
                <article key={item.step}>
                  <span className="pipeline-step">{item.step}</span>
                  <span className="pipeline-icon">
                    <Icon name={item.icon} />
                  </span>
                  <h3>{item.name}</h3>
                  <p>{item.detail}</p>
                  <strong>{item.metric}</strong>
                </article>
              ))}
            </section>
            <section className="server-panel pipeline-log">
              <div className="server-panel-head">
                <div>
                  <span className="section-kicker">PROCESSING LOG</span>
                  <h3>Dòng sự kiện mới nhất</h3>
                </div>
                <button
                  type="button"
                  className="server-outline-button"
                  onClick={() => setActivePage('history')}
                >
                  <Icon name="terminal" size={14} /> Mở Lịch sử
                </button>
              </div>
              <div className="event-stream">
                {streamEvents.map((event) => (
                  <div className="server-event" key={event.id}>
                    <time>{event.time}</time>
                    <span className={`event-type ${event.tone}`}>{event.type}</span>
                    <p>{event.text}</p>
                    <i></i>
                  </div>
                ))}
              </div>
            </section>
          </div>
        )}

        {activeNav === 'commands' && (
          <div className="server-content page-content">
            <div className="page-intro">
              <div>
                <h2>Hàng đợi điều phối lệnh</h2>
                <p>Kiểm soát yêu cầu từ Dashboard đến đúng Client qua TCP.</p>
              </div>
              <button
                type="button"
                className="server-primary-button"
                onClick={() => {
                  refreshAll(false);
                  notify('Đã đồng bộ hàng đợi lệnh');
                }}
              >
                <Icon name="refresh" size={15} /> Làm mới hàng đợi
              </button>
            </div>
            <section className="command-summary">
              <article>
                <span>Đang chờ</span>
                <strong>{pendingCommands.length}</strong>
                <small>Trong hàng đợi</small>
              </article>
              <article>
                <span>Đã hoàn tất</span>
                <strong>{completedCommands.length}</strong>
                <small>
                  Tổng {commands.length} lệnh{failedCommands.length ? ` · ${failedCommands.length} thất bại` : ''}
                </small>
              </article>
              <article>
                <span>Tỷ lệ thành công</span>
                <strong>
                  {commands.length
                    ? `${Math.round((completedCommands.length / commands.length) * 100)}%`
                    : '—'}
                </strong>
                <small>Đồng bộ qua TCP</small>
              </article>
            </section>
            <section className="server-panel command-queue">
              <div className="connection-row command-head">
                <span>Lệnh</span>
                <span>Client đích</span>
                <span>Người yêu cầu</span>
                <span>Thời gian</span>
                <span>Trạng thái</span>
                <span></span>
              </div>
              {commands.slice(0, 20).map((item) => {
                const st = commandTone(item.status);
                const targetHost = item.hostname || hostById[item.client_id];
                const issuer = item.issued_by || item.parameter?.operator || 'admin';
                return (
                  <div className="connection-row command-row" key={item.command_id}>
                    <strong className="command-code">
                      <Icon name="terminal" size={14} />
                      {item.command_type}
                    </strong>
                    <span title={item.client_id}>{targetHost ? `${targetHost}` : item.client_id}</span>
                    <span>{issuer}</span>
                    <span className="mono">{formatRelativeTime(item.finished_at || item.created_at)}</span>
                    <span className={`queue-status ${st.tone}`} title={item.result_message || st.label}>
                      <i></i>
                      {st.label}
                    </span>
                    <button
                      type="button"
                      className="more-button"
                      onClick={() => setActivePage('history')}
                      aria-label="Chi tiết"
                    >
                      •••
                    </button>
                  </div>
                );
              })}
              {commands.length === 0 && (
                <div className="empty-process">Chưa có lệnh nào trong hàng đợi.</div>
              )}
            </section>
          </div>
        )}

        {activeNav === 'configuration' && (
          <div className="server-content page-content">
            <div className="page-intro">
              <div>
                <h2>Cấu hình Server Core</h2>
                <p>Quản lý listener, timeout, xử lý dữ liệu và bảo mật máy chủ.</p>
              </div>
              <button
                type="button"
                className="server-primary-button"
                onClick={() => notify('Đã lưu cấu hình Server Core (cục bộ)')}
              >
                <Icon name="check" size={15} /> Lưu cấu hình
              </button>
            </div>
            <section className="server-settings-grid">
              <div className="server-panel server-settings-card">
                <div className="settings-title">
                  <span className="server-metric-icon blue">
                    <Icon name="wifi" />
                  </span>
                  <div>
                    <h3>TCP Listener</h3>
                    <p>Cấu hình dịch vụ tiếp nhận kết nối</p>
                  </div>
                </div>
                <label className="server-field">
                  <span>Giới hạn kết nối</span>
                  <div>
                    <input
                      value={config.maxConnections}
                      onChange={(e) => setConfig({ ...config, maxConnections: e.target.value })}
                    />
                    <small>clients</small>
                  </div>
                </label>
                <label className="server-field">
                  <span>Thời gian timeout</span>
                  <div>
                    <input
                      value={config.timeoutSeconds}
                      onChange={(e) => setConfig({ ...config, timeoutSeconds: e.target.value })}
                    />
                    <small>giây</small>
                  </div>
                </label>
                <label className="setting-row">
                  <span>
                    <strong>Tự động nhận kết nối</strong>
                    <small>Chấp nhận Client hợp lệ sau xác thực</small>
                  </span>
                  <input
                    type="checkbox"
                    checked={config.autoAccept}
                    onChange={(e) => setConfig({ ...config, autoAccept: e.target.checked })}
                  />
                </label>
              </div>

              <div className="server-panel server-settings-card">
                <div className="settings-title">
                  <span className="server-metric-icon violet">
                    <Icon name="activity" />
                  </span>
                  <div>
                    <h3>Xử lý dữ liệu</h3>
                    <p>Buffer, parser và đồng bộ trạng thái</p>
                  </div>
                </div>
                <label className="server-field">
                  <span>Kích thước buffer</span>
                  <div>
                    <input
                      value={config.bufferSize}
                      onChange={(e) => setConfig({ ...config, bufferSize: e.target.value })}
                    />
                    <small>bytes</small>
                  </div>
                </label>
                <label className="server-field">
                  <span>Chu kỳ heartbeat</span>
                  <div>
                    <input
                      value={config.heartbeatInterval}
                      onChange={(e) => setConfig({ ...config, heartbeatInterval: e.target.value })}
                    />
                    <small>giây</small>
                  </div>
                </label>
                <label className="setting-row">
                  <span>
                    <strong>Kiểm tra JSON schema</strong>
                    <small>Từ chối message không đúng cấu trúc</small>
                  </span>
                  <input
                    type="checkbox"
                    checked={config.validateSchema}
                    onChange={(e) => setConfig({ ...config, validateSchema: e.target.checked })}
                  />
                </label>
              </div>

              <div className="server-panel server-settings-card">
                <div className="settings-title">
                  <span className="server-metric-icon green">
                    <Icon name="shield" />
                  </span>
                  <div>
                    <h3>Xác thực & bảo mật</h3>
                    <p>Bảo vệ giao tiếp giữa Server và Client</p>
                  </div>
                </div>
                <label className="setting-row">
                  <span>
                    <strong>Yêu cầu Client token</strong>
                    <small>Xác thực token trước khi tạo phiên</small>
                  </span>
                  <input
                    type="checkbox"
                    checked={config.requireToken}
                    onChange={(e) => setConfig({ ...config, requireToken: e.target.checked })}
                  />
                </label>
                <label className="setting-row">
                  <span>
                    <strong>Mã hóa message</strong>
                    <small>Mã hóa dữ liệu truyền trong mạng LAN</small>
                  </span>
                  <input
                    type="checkbox"
                    checked={config.encryptMessages}
                    onChange={(e) => setConfig({ ...config, encryptMessages: e.target.checked })}
                  />
                </label>
              </div>

              <div className="server-panel server-settings-card">
                <div className="settings-title">
                  <span className="server-metric-icon cyan">
                    <Icon name="storage" />
                  </span>
                  <div>
                    <h3>Nhật ký hệ thống</h3>
                    <p>Lưu vết kết nối, dữ liệu và lệnh</p>
                  </div>
                </div>
                <label className="server-field">
                  <span>Thời gian lưu log</span>
                  <div>
                    <input
                      value={config.logRetentionDays}
                      onChange={(e) => setConfig({ ...config, logRetentionDays: e.target.value })}
                    />
                    <small>ngày</small>
                  </div>
                </label>
                <label className="setting-row">
                  <span>
                    <strong>Ghi log chi tiết</strong>
                    <small>Bao gồm message và kết quả command</small>
                  </span>
                  <input
                    type="checkbox"
                    checked={config.verboseLogging}
                    onChange={(e) => setConfig({ ...config, verboseLogging: e.target.checked })}
                  />
                </label>
              </div>
            </section>
          </div>
        )}
      </main>

      {mobileNavOpen && (
        <button
          type="button"
          className="mobile-nav-backdrop"
          aria-label="Đóng menu"
          onClick={() => setMobileNavOpen(false)}
        />
      )}
    </div>
  );
}
