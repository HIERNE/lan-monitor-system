import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import {
  STATUS_OFFLINE,
  STATUS_ONLINE,
  getClients,
  getCommands,
  getHealth,
  normalizeClient,
  scheduleClientPowerAction,
  sendCommand,
} from '../services/api';
import { useMonitorSocket } from '../hooks/useMonitorSocket';

const AppContext = createContext(null);
const MAX_HISTORY_POINTS = 20;
const MAX_EVENTS = 60;
const SETTINGS_STORAGE_KEY = 'netwatch_settings_v1';
const THEME_STORAGE_KEY = 'netwatch_dark_mode_v1';

export const DEFAULT_SETTINGS = {
  realtimeUpdates: true,
  overloadAlerts: true,
  overloadThreshold: 85,
  confirmBeforeShutdown: true,
};

function loadSavedSettings() {
  try {
    const raw = window.localStorage.getItem(SETTINGS_STORAGE_KEY);
    if (!raw) return DEFAULT_SETTINGS;
    const parsed = JSON.parse(raw);
    return {
      ...DEFAULT_SETTINGS,
      ...parsed,
      overloadThreshold: Math.min(99, Math.max(50, Number(parsed.overloadThreshold) || 85)),
    };
  } catch {
    return DEFAULT_SETTINGS;
  }
}

function loadSavedDarkMode() {
  try {
    return window.localStorage.getItem(THEME_STORAGE_KEY) === 'true';
  } catch {
    return false;
  }
}

function metricSample(client, collectedAt) {
  const timestamp = client.collected_at || collectedAt;
  if (!timestamp) return null;
  return {
    client_id: client.client_id,
    collected_at: timestamp,
    cpu_usage: client.cpu_usage,
    ram_usage: client.ram_usage,
    disk_usage: client.disk_usage,
    ram_total: client.ram_total,
    ram_used: client.ram_used,
    ram_free: client.ram_free,
    disk_total: client.disk_total,
    disk_used: client.disk_used,
    disk_free: client.disk_free,
    uptime_seconds: client.uptime_seconds,
  };
}

function appendSample(history, sample) {
  if (!sample) return history;
  const previous = history[sample.client_id] || [];
  if (previous[previous.length - 1]?.collected_at === sample.collected_at) return history;
  return {
    ...history,
    [sample.client_id]: [...previous, sample].slice(-MAX_HISTORY_POINTS),
  };
}

export function AppProvider({ children, user, csrfToken, onLogout }) {
  const [clients, setClients] = useState([]);
  const [metricsHistory, setMetricsHistory] = useState({});
  const [commands, setCommands] = useState([]);
  const [health, setHealth] = useState(null);
  const [selectedClientId, setSelectedClientId] = useState(null);
  const [activePage, setActivePage] = useState('dashboard');
  const [searchQuery, setSearchQuery] = useState('');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [darkMode, setDarkMode] = useState(loadSavedDarkMode);
  const [screenModalClientId, setScreenModalClientId] = useState(null);
  const [notice, setNotice] = useState('');
  const [apiError, setApiError] = useState('');
  const [remoteFrame, setRemoteFrame] = useState(null);
  const [remoteSessionClosed, setRemoteSessionClosed] = useState(null);
  const [remoteScreenError, setRemoteScreenError] = useState('');
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [settings, setSettings] = useState(loadSavedSettings);
  const [events, setEvents] = useState([]);
  const [readEventIds, setReadEventIds] = useState(() => new Set());

  const clientsRef = useRef(clients);
  clientsRef.current = clients;

  const settingsRef = useRef(settings);
  settingsRef.current = settings;

  const lastOverloadWarnRef = useRef({});

  const notify = useCallback((message) => {
    setNotice(message);
    window.setTimeout(() => {
      setNotice((previous) => (previous === message ? '' : previous));
    }, 3600);
  }, []);

  const pushEvent = useCallback((item) => {
    const entry = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      timestamp: item.timestamp || new Date().toISOString(),
      ...item,
    };
    setEvents((prev) => [entry, ...prev].slice(0, MAX_EVENTS));
  }, []);

  const refreshAll = useCallback(async (silent = false) => {
    setIsRefreshing(true);
    try {
      const [clientsResult, commandsResult, healthResult] = await Promise.all([
        getClients(),
        getCommands(),
        getHealth(),
      ]);
      setClients(clientsResult.data);
      setCommands(commandsResult.data);
      setHealth(healthResult);
      setSelectedClientId((current) =>
        clientsResult.data.some((client) => client.client_id === current)
          ? current
          : clientsResult.data[0]?.client_id || null,
      );
      setMetricsHistory((previous) => {
        let next = previous;
        for (const client of clientsResult.data) {
          next = appendSample(next, metricSample(client));
        }
        return next;
      });
      setApiError('');
      if (!silent) notify('Đã đồng bộ dữ liệu trực tiếp từ Server');
      return true;
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Không thể đồng bộ dữ liệu từ Server';
      setApiError(message);
      if (!silent) notify(`Lỗi đồng bộ: ${message}`);
      return false;
    } finally {
      setIsRefreshing(false);
    }
  }, [notify]);

  useEffect(() => {
    refreshAll(true);
  }, [refreshAll]);

  const handleSocketEvent = useCallback((event) => {
    const type = event?.type;
    const data = event?.data || event;
    if (type === 'remote_screen_frame') {
      setRemoteFrame(data);
      setRemoteScreenError('');
      return;
    }
    if (type === 'remote_screen_error') {
      setRemoteScreenError(data);
      return;
    }
    if (type === 'remote_session_closed') {
      setRemoteSessionClosed(data);
      setRemoteFrame((current) => (current?.session_id === data.session_id ? null : current));
      setRemoteScreenError((current) => (current?.session_id === data.session_id ? '' : current));
      return;
    }
    if (!type || !data?.client_id) return;

    const currentSettings = settingsRef.current;
    const currentClients = clientsRef.current;
    const receivedAt = event.received_at || new Date().toISOString();
    const matchedClient = currentClients.find((c) => c.client_id === data.client_id);
    const hostname = data.hostname || matchedClient?.hostname || data.client_id;

    if (type === 'client_online') {
      pushEvent({
        kind: 'online',
        title: `${hostname} đã trực tuyến`,
        detail: 'Thiết bị kết nối lại TCP Server',
        client_id: data.client_id,
        timestamp: receivedAt,
      });
      if (!matchedClient) {
        refreshAll(true);
        return;
      }
      setClients((previous) =>
        previous.map((client) =>
          client.client_id === data.client_id
            ? { ...client, status: STATUS_ONLINE, last_seen: data.last_seen || receivedAt }
            : client,
        ),
      );
      return;
    }

    if (type === 'client_offline') {
      pushEvent({
        kind: 'offline',
        title: `${hostname} ngoại tuyến`,
        detail: data.reason ? `Lý do: ${data.reason}` : 'Mất kết nối hoặc quá hạn heartbeat',
        client_id: data.client_id,
        timestamp: receivedAt,
      });
      setClients((previous) =>
        previous.map((client) =>
          client.client_id === data.client_id
            ? { ...client, status: STATUS_OFFLINE }
            : client,
        ),
      );
      return;
    }

    if (type === 'metric_updated') {
      if (!currentSettings.realtimeUpdates) return;

      if (!matchedClient) {
        refreshAll(true);
        return;
      }

      setClients((previous) =>
        previous.map((client) => {
          if (client.client_id !== data.client_id) return client;
          return normalizeClient({
            ...client,
            ...data,
            status: STATUS_ONLINE,
            last_seen: data.last_seen || receivedAt,
          });
        }),
      );

      const sample = metricSample(
        { ...data, collected_at: data.collected_at || receivedAt },
        receivedAt,
      );
      setMetricsHistory((previous) => appendSample(previous, sample));

      if (currentSettings.overloadAlerts) {
        const threshold = Number(currentSettings.overloadThreshold) || 85;
        const cpu = Number(data.cpu_usage ?? 0);
        const ram = Number(data.ram_usage ?? 0);
        if (cpu >= threshold || ram >= threshold) {
          const now = Date.now();
          const lastWarn = lastOverloadWarnRef.current[data.client_id] || 0;
          if (now - lastWarn > 30000) {
            lastOverloadWarnRef.current[data.client_id] = now;
            pushEvent({
              kind: 'warning',
              title: `Cảnh báo quá tải · ${hostname}`,
              detail: `CPU ${cpu.toFixed(1)}% · RAM ${ram.toFixed(1)}% (ngưỡng ${threshold}%)`,
              client_id: data.client_id,
              timestamp: receivedAt,
            });
          }
        }
      }
      return;
    }

    if (type === 'command_result' && data.command_id) {
      if (typeof data.status !== 'string') {
        setApiError('Sự kiện command_result thiếu trạng thái');
        return;
      }
      const upperStatus = data.status.toUpperCase();
      setCommands((previous) =>
        previous.map((command) =>
          command.command_id === data.command_id
            ? { ...command, status: upperStatus }
            : command,
        ),
      );
      pushEvent({
        kind: upperStatus === 'SUCCESS' ? 'command_ok' : 'command_fail',
        title: `Kết quả lệnh · ${hostname}`,
        detail: `${data.command_id} → ${upperStatus}`,
        client_id: data.client_id,
        timestamp: receivedAt,
      });
      refreshAll(true);
    }
  }, [pushEvent, refreshAll]);

  const { connectionMode, lastSyncAt } = useMonitorSocket({ onEvent: handleSocketEvent });

  const selectedClient = useMemo(
    () => clients.find((client) => client.client_id === selectedClientId) || clients[0] || null,
    [clients, selectedClientId],
  );

  const screenModalClient = useMemo(
    () => (screenModalClientId ? clients.find((client) => client.client_id === screenModalClientId) || null : null),
    [clients, screenModalClientId],
  );

  const setScreenModalClient = useCallback((clientOrNull) => {
    setScreenModalClientId(clientOrNull ? clientOrNull.client_id : null);
  }, []);

  const openClientDetail = useCallback((clientId) => {
    setSelectedClientId(clientId);
    setActivePage('clientDetail');
    setMobileNavOpen(false);
  }, []);

  const executeCommand = useCallback(async ({ client_id, command_type, parameter = {} }) => {
    const targetClient = clientsRef.current.find((c) => c.client_id === client_id);
    const hostname = targetClient?.hostname || client_id;
    try {
      const { command } =
        command_type === 'SHUTDOWN' || command_type === 'RESTART'
          ? await scheduleClientPowerAction(
              client_id,
              command_type === 'SHUTDOWN' ? 'shutdown' : 'restart',
              csrfToken,
            )
          : await sendCommand({ client_id, command_type, parameter, csrfToken });
      setCommands((previous) => [
        command,
        ...previous.filter((item) => item.command_id !== command.command_id),
      ]);
      pushEvent({
        kind: 'command_sent',
        title: `Đã gửi ${command_type} → ${hostname}`,
        detail: `Mã lệnh: ${command.command_id}`,
        client_id,
      });
      notify(`Đã gửi ${command_type} tới ${hostname}`);
      return command;
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Không thể gửi lệnh';
      pushEvent({
        kind: 'command_fail',
        title: `Không thể gửi ${command_type} → ${hostname}`,
        detail: message,
        client_id,
      });
      notify(`Lỗi gửi lệnh: ${message}`);
      return null;
    }
  }, [csrfToken, notify, pushEvent]);

  const updateSettings = useCallback((next) => {
    const sanitized = {
      ...DEFAULT_SETTINGS,
      ...next,
      overloadThreshold: Math.min(99, Math.max(50, Number(next.overloadThreshold) || 85)),
    };
    setSettings(sanitized);
    try {
      window.localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(sanitized));
    } catch {
      // ignore storage errors
    }
    notify('Đã lưu cấu hình hệ thống');
  }, [notify]);

  const toggleDarkMode = useCallback(() => {
    setDarkMode((current) => {
      const next = !current;
      try {
        window.localStorage.setItem(THEME_STORAGE_KEY, String(next));
      } catch {
        // ignore storage errors
      }
      return next;
    });
  }, []);

  const markAllEventsRead = useCallback(() => {
    setReadEventIds(new Set(events.map((e) => e.id)));
  }, [events]);

  const overloadedClients = useMemo(() => {
    if (!settings.overloadAlerts) return [];
    const threshold = Number(settings.overloadThreshold) || 85;
    return clients.filter(
      (c) =>
        c.status === STATUS_ONLINE &&
        ((c.cpu_usage != null && c.cpu_usage >= threshold) ||
          (c.ram_usage != null && c.ram_usage >= threshold)),
    );
  }, [clients, settings.overloadAlerts, settings.overloadThreshold]);

  const unreadEventCount = useMemo(
    () => events.filter((e) => !readEventIds.has(e.id)).length,
    [events, readEventIds],
  );

  const value = {
    clients,
    user,
    csrfToken,
    onLogout,
    metricsHistory,
    commands,
    health,
    selectedClientId,
    setSelectedClientId,
    selectedClient,
    activePage,
    setActivePage,
    searchQuery,
    setSearchQuery,
    mobileNavOpen,
    setMobileNavOpen,
    darkMode,
    toggleDarkMode,
    screenModalClient,
    setScreenModalClient,
    notice,
    notify,
    apiError,
    remoteFrame,
    remoteSessionClosed,
    remoteScreenError,
    isRefreshing,
    connectionMode,
    lastSyncAt,
    settings,
    updateSettings,
    events,
    unreadEventCount,
    markAllEventsRead,
    overloadedClients,
    refreshAll,
    openClientDetail,
    executeCommand,
  };

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp() {
  const context = useContext(AppContext);
  if (!context) throw new Error('useApp phải được dùng bên trong AppProvider');
  return context;
}
