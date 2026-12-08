import { useEffect, useRef, useState } from 'react';
import { WS_URL } from '../services/api';

export function useMonitorSocket({ onEvent } = {}) {
  const [connectionMode, setConnectionMode] = useState('connecting');
  const [lastSyncAt, setLastSyncAt] = useState(null);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  useEffect(() => {
    let socket;
    let reconnectTimer;
    let disposed = false;
    let retryDelay = 3000;

    const connect = () => {
      if (disposed) return;
      setConnectionMode('connecting');
      try {
        socket = new WebSocket(WS_URL);
      } catch {
        setConnectionMode('offline');
        scheduleReconnect();
        return;
      }

      socket.onopen = () => {
        if (disposed) return;
        retryDelay = 3000;
        setConnectionMode('live');
      };

      socket.onmessage = (message) => {
        if (disposed) return;
        try {
          const event = JSON.parse(message.data);
          setLastSyncAt(event.received_at || new Date().toISOString());
          setConnectionMode('live');
          onEventRef.current?.(event);
        } catch {
          setConnectionMode('error');
        }
      };

      socket.onerror = () => socket?.close();
      socket.onclose = () => {
        if (disposed) return;
        setConnectionMode('offline');
        scheduleReconnect();
      };
    };

    const scheduleReconnect = () => {
      if (disposed || reconnectTimer) return;
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        retryDelay = Math.min(retryDelay * 1.5, 15000);
        connect();
      }, retryDelay);
    };

    connect();
    return () => {
      disposed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (socket) {
        socket.onopen = null;
        socket.onmessage = null;
        socket.onerror = null;
        socket.onclose = null;
        socket.close();
      }
    };
  }, []);

  return { connectionMode, lastSyncAt };
}
