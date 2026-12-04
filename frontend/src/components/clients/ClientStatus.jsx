import React from 'react';
import { STATUS_ONLINE } from '../../services/api';

export default function ClientStatus({ status, warning = false }) {
  const isOnline = String(status || '').toLowerCase() === STATUS_ONLINE;
  if (isOnline && warning) {
    return (
      <span className="status-pill warning">
        <i></i>
        Tải cao
      </span>
    );
  }
  return (
    <span className={`status-pill ${isOnline ? 'online' : 'offline'}`}>
      <i></i>
      {isOnline ? 'Online' : 'Offline'}
    </span>
  );
}
