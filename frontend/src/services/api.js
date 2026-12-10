const TCP_SERVER_STORAGE_KEY = "lan-monitor.tcp-server";

export function getTcpServerConfig() {
  try {
    const raw = window.localStorage.getItem(TCP_SERVER_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      const host = String(parsed?.host || "").trim();
      const port = Number(parsed?.port);
      if (host && Number.isInteger(port) && port >= 1 && port <= 65535) {
        return { host, port };
      }
    }
  } catch {
    // ignore
  }
  return { host: "127.0.0.1", port: 9001 };
}

export function saveTcpServerConfig(host, port) {
  const clean = { host: String(host || "").trim(), port: Number(port) };
  if (
    !clean.host ||
    /\s/.test(clean.host) ||
    clean.host.length > 253 ||
    !Number.isInteger(clean.port) ||
    clean.port < 1 ||
    clean.port > 65535
  ) {
    throw new Error("Địa chỉ Server không hợp lệ; cổng phải từ 1 đến 65535");
  }
  window.localStorage.setItem(TCP_SERVER_STORAGE_KEY, JSON.stringify(clean));
  if (window.netwatch?.setServer) {
    return window.netwatch.setServer(clean.host, clean.port);
  }
  return Promise.resolve(clean);
}

export function getApiBaseUrl() {
  const cfg = getTcpServerConfig();
  return `${cfg.host}:${cfg.port}`;
}

export function saveApiBaseUrl(value) {
  const [host, portStr] = String(value || "127.0.0.1:9001").split(":");
  return saveTcpServerConfig(host, Number(portStr) || 9001);
}

export const STATUS_ONLINE = "online";
export const STATUS_OFFLINE = "offline";

export const COMMAND_TYPES = {
  PING_TEST: "PING_TEST",
  GET_CONFIG: "GET_CONFIG",
  SCREEN: "SCREEN",
  RESTART: "RESTART",
  SHUTDOWN: "SHUTDOWN",
  LIST_PROCESSES: "LIST_PROCESSES",
  TERMINATE_PROCESS: "TERMINATE_PROCESS",
  TERMINATE_PROCESS_GROUP: "TERMINATE_PROCESS_GROUP",
};

export const MIDTERM_ALLOWED_COMMANDS = [COMMAND_TYPES.PING_TEST];

export const COMMAND_META = [
  {
    type: COMMAND_TYPES.SCREEN,
    label: "Giám sát Screen",
    desc: "Xem telemetry; chưa có luồng hình ảnh",
    icon: "monitor",
    tone: "primary",
    midtermAllowed: false,
    opensModal: true,
    needsConfirm: false,
  },
  {
    type: COMMAND_TYPES.PING_TEST,
    label: "Ping Test",
    desc: "Kiểm tra phản hồi TCP",
    icon: "wifi",
    tone: "violet",
    midtermAllowed: true,
    opensModal: false,
    needsConfirm: false,
  },
  {
    type: COMMAND_TYPES.RESTART,
    label: "Khởi động lại",
    desc: "Restart thiết bị từ xa",
    icon: "restart",
    tone: "amber",
    midtermAllowed: false,
    opensModal: false,
    needsConfirm: true,
  },
  {
    type: COMMAND_TYPES.SHUTDOWN,
    label: "Tắt máy",
    desc: "Shutdown an toàn",
    icon: "power",
    tone: "danger",
    midtermAllowed: false,
    opensModal: false,
    needsConfirm: true,
  },
];

function numberOrNull(value) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

export function formatBytes(bytes) {
  const value = numberOrNull(bytes);
  if (value === null) return "—";
  if (value === 0) return "0 B";
  if (value < 0) return "—";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  const idx = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
  const amount = value / 1024 ** idx;
  return `${amount >= 100 ? amount.toFixed(0) : amount.toFixed(1)} ${units[idx]}`;
}

export function formatUptime(uptimeSeconds) {
  const value = numberOrNull(uptimeSeconds);
  if (value === null || value < 0) return "—";
  let seconds = Math.floor(value);
  const days = Math.floor(seconds / 86400);
  seconds %= 86400;
  const hours = Math.floor(seconds / 3600);
  seconds %= 3600;
  const minutes = Math.floor(seconds / 60);
  seconds %= 60;
  const parts = [];
  if (days) parts.push(`${days} ngày`);
  if (hours) parts.push(`${hours} giờ`);
  if (minutes) parts.push(`${minutes} phút`);
  if (seconds || parts.length === 0) parts.push(`${seconds} giây`);
  return parts.join(" ");
}

export function formatClockTime(iso) {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleTimeString("vi-VN", { hour12: false });
}

export function formatRelativeTime(iso) {
  if (!iso) return "Chưa có";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  const difference = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
  if (difference < 10) return "Vừa xong";
  if (difference < 60) return `${difference} giây trước`;
  const minutes = Math.floor(difference / 60);
  if (minutes < 60) return `${minutes} phút trước`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} giờ trước`;
  return `${Math.floor(hours / 24)} ngày trước`;
}

export function normalizeClient(raw) {
  const status = String(raw.status || "").toLowerCase();
  if (status !== STATUS_ONLINE && status !== STATUS_OFFLINE) {
    throw new Error(`Trạng thái thiết bị không hợp lệ: ${raw.status}`);
  }
  const normalized = {
    ...raw,
    status,
  };
  for (const field of [
    "cpu_usage",
    "ram_usage",
    "disk_usage",
    "ram_total",
    "ram_used",
    "ram_free",
    "disk_total",
    "disk_used",
    "disk_free",
    "uptime_seconds",
    "cpu_cores",
    "cpu_threads",
  ]) {
    normalized[field] = numberOrNull(raw[field]);
  }
  return normalized;
}

export function normalizeCommand(raw) {
  if (
    !raw ||
    typeof raw.command_id !== "string" ||
    typeof raw.client_id !== "string" ||
    typeof raw.command_type !== "string" ||
    typeof raw.status !== "string"
  ) {
    throw new Error("Bản ghi lệnh từ API không đủ các trường bắt buộc");
  }
  return {
    ...raw,
    parameter: raw.parameter ?? {},
    status: raw.status.toUpperCase(),
    result_message: raw.result_message ?? "",
    exit_code: raw.exit_code ?? null,
    created_at: raw.created_at || null,
    finished_at: raw.completed_at || raw.finished_at || null,
  };
}

async function rpcCall(action, params = {}) {
  const bridge = window.netwatch;
  if (!bridge?.rpc) {
    throw new Error("Ứng dụng chỉ hỗ trợ chạy qua Electron Desktop (TCP IPC)");
  }
  const res = await bridge.rpc(action, params);
  if (res && typeof res === "object" && "__rpcOk" in res) {
    if (res.__rpcOk) return res.data;
    const error = new Error(res.error || "Lỗi kết nối TCP RPC");
    error.status = res.status || 500;
    if (error.status === 401 && action !== "auth.login" && action !== "auth.me") {
      window.dispatchEvent(new Event("auth:expired"));
    }
    throw error;
  }
  return res;
}

export async function login(username, password) {
  return rpcCall("auth.login", { username, password });
}

export async function getCurrentUser() {
  return rpcCall("auth.me");
}

export async function logout() {
  return rpcCall("auth.logout");
}

export async function getUsers() {
  return rpcCall("users.list");
}

export async function createUser({ username, password, role }) {
  return rpcCall("users.create", { username, password, role });
}

export async function updateUser(username, changes) {
  return rpcCall("users.update", { username, ...changes });
}

export async function startRemoteSession(client_id) {
  return rpcCall("remote.start", { client_id });
}

export async function stopRemoteSession(sessionId) {
  return rpcCall("remote.stop", { session_id: sessionId });
}

export async function scheduleRemotePowerAction(sessionId, action) {
  const result = await rpcCall("remote.power", { session_id: sessionId, action });
  if (!result || typeof result !== "object" || Array.isArray(result)) {
    throw new Error("Server trả về dữ liệu lệnh nguồn không đúng định dạng");
  }
  return { live: true, command: normalizeCommand(result) };
}

export async function scheduleClientPowerAction(clientId, action) {
  const result = await rpcCall("remote.client_power", { client_id: clientId, action });
  if (!result || typeof result !== "object" || Array.isArray(result)) {
    throw new Error("Server trả về dữ liệu lệnh nguồn không đúng định dạng");
  }
  return { live: true, command: normalizeCommand(result) };
}

export async function getRemoteAudit(limit = 20) {
  return rpcCall("remote.audit", { limit });
}

export async function getRemoteFiles(sessionId, rootIndex = null, path = "") {
  return rpcCall("remote.files", { session_id: sessionId, root_index: rootIndex, path });
}

export async function previewRemoteFile(sessionId, root_index, path) {
  return rpcCall("remote.preview", { session_id: sessionId, root_index, path });
}

export async function downloadRemoteFile(sessionId, root_index, path) {
  const result = await rpcCall("remote.download", { session_id: sessionId, root_index, path });
  const binary = window.atob(result.content_b64 || "");
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Blob([bytes], { type: "application/octet-stream" });
}

export async function getHealth() {
  return rpcCall("health.get");
}

export async function getClientMetrics(clientId, limit = 1) {
  const result = await rpcCall("clients.metrics", { client_id: clientId, limit });
  if (!Array.isArray(result)) {
    throw new Error("Server metrics trả về dữ liệu không đúng định dạng");
  }
  return { live: true, data: result };
}

export async function getClients() {
  const result = await rpcCall("clients.list");
  if (!Array.isArray(result)) {
    throw new Error("Server clients.list trả về dữ liệu không đúng định dạng");
  }
  const clients = await Promise.all(
    result.map(async (client) => {
      const { data: metrics } = await getClientMetrics(client.client_id);
      return normalizeClient({ ...client, ...(metrics[0] || {}) });
    }),
  );
  return { live: true, data: clients };
}

export async function getCommands(clientId = null) {
  const result = await rpcCall("commands.list", { client_id: clientId, limit: 100 });
  if (!Array.isArray(result)) {
    throw new Error("Server commands.list trả về dữ liệu không đúng định dạng");
  }
  return { live: true, data: result.map(normalizeCommand) };
}

export async function sendCommand({ client_id, command_type, parameter = {} }) {
  const result = await rpcCall("commands.send", { client_id, command_type, parameter });
  if (!result || typeof result !== "object" || Array.isArray(result)) {
    throw new Error("Server gửi lệnh trả về dữ liệu không đúng định dạng");
  }
  return { live: true, command: normalizeCommand(result) };
}

export async function executeProcessCommand(clientId, commandType, parameter) {
  const accepted = await rpcCall("commands.send", {
    client_id: clientId,
    command_type: commandType,
    parameter,
  });
  const deadline = Date.now() + 30000;
  let command = normalizeCommand(accepted);
  while (command.status === "PENDING" && Date.now() < deadline) {
    await new Promise((resolve) => window.setTimeout(resolve, 500));
    command = normalizeCommand(await rpcCall("commands.get", { command_id: command.command_id }));
  }
  if (command.status === "PENDING") {
    throw new Error("Agent chưa phản hồi trong 30 giây; kiểm tra kết nối rồi thử tải lại.");
  }
  if (command.status !== "SUCCESS") {
    throw new Error(command.result_message || "Agent không thể xử lý lệnh quản lý tiến trình");
  }
  if (commandType === COMMAND_TYPES.LIST_PROCESSES) {
    try {
      const result = JSON.parse(command.result_message);
      if (!result || typeof result !== "object" || Array.isArray(result)) {
        throw new Error("Dữ liệu danh sách tiến trình không hợp lệ");
      }
      return { result };
    } catch (error) {
      throw new Error(`Agent trả về danh sách tiến trình không hợp lệ: ${error.message}`);
    }
  }
  return { result: { message: command.result_message } };
}
