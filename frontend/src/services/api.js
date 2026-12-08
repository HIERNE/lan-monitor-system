export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

const API_BASE_URL_STORAGE_KEY = "lan-monitor.api-base-url";

export function getApiBaseUrl() {
  const saved = window.localStorage.getItem(API_BASE_URL_STORAGE_KEY);
  return (saved || API_BASE_URL || window.location.origin).replace(/\/$/, "");
}

export function saveApiBaseUrl(url) {
  if (url) window.localStorage.setItem(API_BASE_URL_STORAGE_KEY, url.replace(/\/$/, ""));
  else window.localStorage.removeItem(API_BASE_URL_STORAGE_KEY);
}

const defaultWsUrl = () => {
  const url = new URL(getApiBaseUrl());
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname = "/ws";
  url.search = "";
  url.hash = "";
  return url.toString();
};

export const WS_URL = import.meta.env.VITE_WS_URL || defaultWsUrl();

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

async function fetchJson(path, options = {}) {
  let response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      ...options,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
    });
  } catch (error) {
    throw new Error(`Không kết nối được API: ${error.message}`);
  }

  let body;
  try {
    body = await response.json();
  } catch {
    if (response.ok) throw new Error("API trả về nội dung không phải JSON hợp lệ");
    body = null;
  }
  if (!response.ok) {
    const error = new Error(body?.detail || `API trả về lỗi HTTP ${response.status}`);
    error.status = response.status;
    if (
      response.status === 401 &&
      path !== "/api/auth/login" &&
      path !== "/api/auth/me"
    ) {
      window.dispatchEvent(new Event("auth:expired"));
    }
    throw error;
  }
  return body;
}

export async function login(username, password) {
  return fetchJson("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export async function getCurrentUser() {
  return fetchJson("/api/auth/me");
}

export async function logout(csrfToken) {
  return fetchJson("/api/auth/logout", {
    method: "POST",
    headers: { "X-CSRF-Token": csrfToken },
  });
}

export async function getUsers() {
  return fetchJson("/api/auth/users");
}

export async function createUser({ username, password, role, csrfToken }) {
  return fetchJson("/api/auth/users", {
    method: "POST",
    body: JSON.stringify({ username, password, role }),
    headers: { "X-CSRF-Token": csrfToken },
  });
}

export async function updateUser(username, changes, csrfToken) {
  return fetchJson(`/api/auth/users/${encodeURIComponent(username)}`, {
    method: "PATCH",
    body: JSON.stringify(changes),
    headers: { "X-CSRF-Token": csrfToken },
  });
}

export async function startRemoteSession(client_id, csrfToken) {
  return fetchJson("/api/remote/sessions", {
    method: "POST",
    body: JSON.stringify({ client_id }),
    headers: { "X-CSRF-Token": csrfToken },
  });
}

export async function stopRemoteSession(sessionId, csrfToken) {
  return fetchJson(`/api/remote/sessions/${encodeURIComponent(sessionId)}/stop`, {
    method: "POST",
    headers: { "X-CSRF-Token": csrfToken },
  });
}

export async function scheduleRemotePowerAction(sessionId, action, csrfToken) {
  const result = await fetchJson(
    `/api/remote/sessions/${encodeURIComponent(sessionId)}/power-action`,
    {
      method: "POST",
      body: JSON.stringify({ action }),
      headers: { "X-CSRF-Token": csrfToken },
    },
  );
  if (!result || typeof result !== "object" || Array.isArray(result)) {
    throw new Error("API lên lịch lệnh nguồn trả về dữ liệu không đúng định dạng");
  }
  return { live: true, command: normalizeCommand(result) };
}

export async function scheduleClientPowerAction(clientId, action, csrfToken) {
  const result = await fetchJson(
    `/api/remote/clients/${encodeURIComponent(clientId)}/power-action`,
    {
      method: "POST",
      body: JSON.stringify({ action }),
      headers: { "X-CSRF-Token": csrfToken },
    },
  );
  if (!result || typeof result !== "object" || Array.isArray(result)) {
    throw new Error("API lên lịch lệnh nguồn trả về dữ liệu không đúng định dạng");
  }
  return { live: true, command: normalizeCommand(result) };
}

export async function getRemoteAudit(limit = 20) {
  return fetchJson(`/api/remote/audit?limit=${encodeURIComponent(limit)}`);
}

export async function getRemoteFiles(sessionId, rootIndex = null, path = "") {
  const query = new URLSearchParams();
  if (rootIndex !== null) query.set("root_index", String(rootIndex));
  if (path) query.set("path", path);
  return fetchJson(`/api/remote/sessions/${encodeURIComponent(sessionId)}/files?${query}`);
}

export async function previewRemoteFile(sessionId, root_index, path, csrfToken) {
  return fetchJson(`/api/remote/sessions/${encodeURIComponent(sessionId)}/preview`, {
    method: "POST",
    body: JSON.stringify({ root_index, path }),
    headers: { "X-CSRF-Token": csrfToken },
  });
}

export async function downloadRemoteFile(sessionId, root_index, path, csrfToken) {
  let response;
  try {
    response = await fetch(`${getApiBaseUrl()}/api/remote/sessions/${encodeURIComponent(sessionId)}/download`, {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify({ root_index, path }),
    });
  } catch (error) {
    throw new Error(`Không kết nối được API: ${error.message}`);
  }
  if (!response.ok) {
    let detail = `API trả về lỗi HTTP ${response.status}`;
    try {
      detail = (await response.json()).detail || detail;
    } catch {
      // Keep the HTTP status when the server does not return JSON.
    }
    if (response.status === 401) window.dispatchEvent(new Event("auth:expired"));
    throw new Error(detail);
  }
  return response.blob();
}

export async function getHealth() {
  return fetchJson("/api/health");
}

export async function getClientMetrics(clientId, limit = 1) {
  const path = `/api/clients/${encodeURIComponent(clientId)}/metrics?limit=${encodeURIComponent(limit)}`;
  const result = await fetchJson(path);
  if (!Array.isArray(result)) {
    throw new Error("API metrics trả về dữ liệu không đúng định dạng");
  }
  return { live: true, data: result };
}

export async function getClients() {
  const result = await fetchJson("/api/clients");
  if (!Array.isArray(result)) {
    throw new Error("API /api/clients trả về dữ liệu không đúng định dạng");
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
  const query = new URLSearchParams({ limit: "100" });
  if (clientId) query.set("client_id", clientId);
  const result = await fetchJson(`/api/commands?${query}`);
  if (!Array.isArray(result)) {
    throw new Error("API /api/commands trả về dữ liệu không đúng định dạng");
  }
  return { live: true, data: result.map(normalizeCommand) };
}

export async function sendCommand({ client_id, command_type, parameter = {}, csrfToken }) {
  const path = `/api/clients/${encodeURIComponent(client_id)}/commands`;
  const result = await fetchJson(path, {
    method: "POST",
    body: JSON.stringify({ command_type, parameter }),
    headers: { "X-CSRF-Token": csrfToken },
  });
  if (!result || typeof result !== "object" || Array.isArray(result)) {
    throw new Error("API gửi lệnh trả về dữ liệu không đúng định dạng");
  }
  return { live: true, command: normalizeCommand(result) };
}

export async function executeProcessCommand(clientId, commandType, parameter, token, csrfToken) {
  const path = `/api/clients/${encodeURIComponent(clientId)}/commands`;
  const accepted = await fetchJson(path, {
    method: "POST",
    body: JSON.stringify({ command_type: commandType, parameter }),
    headers: {
      "X-CSRF-Token": csrfToken,
      "X-Process-Control-Token": token,
    },
  });
  const deadline = Date.now() + 30000;
  let command = normalizeCommand(accepted);
  while (command.status === "PENDING" && Date.now() < deadline) {
    await new Promise((resolve) => window.setTimeout(resolve, 500));
    command = normalizeCommand(await fetchJson(`/api/commands/${encodeURIComponent(command.command_id)}`));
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
