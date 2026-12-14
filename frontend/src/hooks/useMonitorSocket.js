import { useEffect, useRef, useState } from 'react';

export function useMonitorSocket({ onEvent } = {}) {
  const [connectionMode, setConnectionMode] = useState('connecting');
  const [lastSyncAt, setLastSyncAt] = useState(null);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  useEffect(() => {
    const bridge = window.netwatch;
    if (!bridge) {
      setConnectionMode('offline');
      return undefined;
    }

    bridge.getServer().then((info) => {
      setConnectionMode(info?.connected ? 'live' : 'connecting');
    }).catch(() => {});

    const unsubStatus = bridge.onStatus((status) => {
      setConnectionMode(status || 'offline');
    });

    const unsubEvent = bridge.onEvent((event) => {
      setLastSyncAt(event?.received_at || new Date().toISOString());
      setConnectionMode('live');
      onEventRef.current?.(event);
    });

    return () => {
      unsubStatus?.();
      unsubEvent?.();
    };
  }, []);

  return { connectionMode, lastSyncAt };
}
