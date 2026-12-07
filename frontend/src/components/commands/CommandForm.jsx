import React, { useEffect, useState } from 'react';
import { Icon } from '../Icons';
import { useApp } from '../../context/AppContext';
import { COMMAND_META, COMMAND_TYPES, STATUS_ONLINE, formatClockTime } from '../../services/api';

/**
 * components/commands/CommandForm.jsx - Gửi lệnh điều khiển tới Agent.
 * Giao diện 4 thẻ lệnh theo chuẩn thiết kế + thanh gửi PING_TEST tùy chỉnh tham số.
 */
export default function CommandForm({ client, onSendCommand }) {
  const { settings, commands, user, setScreenModalClient, setActivePage } = useApp();
  const [echoText, setEchoText] = useState('pong');
  const [pendingConfirm, setPendingConfirm] = useState(null);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    setPendingConfirm(null);
  }, [client?.client_id]);

  if (!client || !['operator', 'admin'].includes(user?.role)) return null;
  const isAdmin = user.role === 'admin';
  const isPowerAction = (type) =>
    type === COMMAND_TYPES.RESTART || type === COMMAND_TYPES.SHUTDOWN;
  const canRunCommand = (meta) =>
    Boolean(meta && (meta.midtermAllowed || (isAdmin && isPowerAction(meta.type))));
  const powerActionDelay = pendingConfirm === COMMAND_TYPES.RESTART ? 20 : 60;
  const isOffline = client.status !== STATUS_ONLINE;
  const latestCmd = commands.find((c) => c.client_id === client.client_id);

  const runCommand = async (meta) => {
    if (!canRunCommand(meta) || isOffline) return;
    setPendingConfirm(null);
    setSending(true);
    try {
      const parameter =
        meta.type === COMMAND_TYPES.PING_TEST ? { echo: echoText.trim() || 'pong' } : {};
      await onSendCommand({
        client_id: client.client_id,
        command_type: meta.type,
        parameter,
      });
    } finally {
      setSending(false);
    }
  };

  const handleCardClick = async (meta) => {
    if (sending) return;
    if (meta.opensModal) {
      setScreenModalClient(client);
      return;
    }
    if (isOffline || !canRunCommand(meta)) return;

    const needsConfirmation =
      isPowerAction(meta.type) || (meta.needsConfirm && settings.confirmBeforeShutdown);
    if (needsConfirmation && pendingConfirm !== meta.type) {
      setPendingConfirm(meta.type);
      return;
    }

    await runCommand(meta);
  };

  return (
    <div className="panel">
      <div className="panel-heading">
        <div>
          <h2>Điều khiển thiết bị</h2>
          <p>Lệnh sẽ được gửi trực tiếp đến Agent</p>
        </div>
        <span className="secure">
          <Icon name="shield" size={14} /> Kết nối bảo mật
        </span>
      </div>

      <div className="command-grid">
        {COMMAND_META.map((meta) => {
          const canRun = canRunCommand(meta);
          const disabled = sending || (!meta.opensModal && (isOffline || !canRun));
          return (
            <button
              type="button"
              key={meta.type}
              className={`command ${meta.tone}`}
              disabled={disabled}
              onClick={() => handleCardClick(meta)}
              title={
                !canRun && isPowerAction(meta.type)
                  ? 'Chỉ Admin được gửi lệnh nguồn'
                  : !canRun && !meta.opensModal
                    ? 'Lệnh này hiện chưa được bật'
                  : meta.desc
              }
            >
              <span>
                <Icon name={meta.icon} />
              </span>
              <div>
                <strong>{meta.label}</strong>
                <small>{meta.desc}</small>
              </div>
              <Icon name="chevron" size={15} />
            </button>
          );
        })}
      </div>

      {pendingConfirm && (
        <div className="confirm-banner">
          <span>
            Xác nhận <strong>{isPowerAction(pendingConfirm) ? 'lên lịch' : 'gửi'}</strong> lệnh{' '}
            <strong>{pendingConfirm}</strong> tới <strong>{client.hostname}</strong> ({client.ip_address || client.client_id})?
            {isPowerAction(pendingConfirm) && (
              <em className="confirm-note">
                {' '}Agent sẽ chờ {powerActionDelay} giây; người tại máy có thể hủy bằng lệnh <code>shutdown /a</code>.
              </em>
            )}
          </span>
          <div className="confirm-actions">
            <button type="button" className="secondary-button" onClick={() => setPendingConfirm(null)}>
              Hủy
            </button>
            <button
              type="button"
              className="danger-button"
              onClick={() => runCommand(COMMAND_META.find((m) => m.type === pendingConfirm))}
            >
              {isPowerAction(pendingConfirm) ? 'Xác nhận lên lịch' : 'Xác nhận gửi'}
            </button>
          </div>
        </div>
      )}

      <div className="command-custom-bar">
        <span className="param-label">PING_TEST echo:</span>
        <input
          className="param-input"
          value={echoText}
          onChange={(e) => setEchoText(e.target.value)}
          placeholder='Chuỗi echo (mặc định "pong")'
          disabled={isOffline}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !isOffline && !sending) {
              runCommand(COMMAND_META.find((m) => m.type === COMMAND_TYPES.PING_TEST));
            }
          }}
        />
        <button
          type="button"
          className="primary-button"
          disabled={isOffline || sending}
          onClick={() => runCommand(COMMAND_META.find((m) => m.type === COMMAND_TYPES.PING_TEST))}
        >
          <Icon name="send" size={14} /> {sending ? 'Đang gửi...' : 'Gửi PING_TEST'}
        </button>

        {latestCmd && (
          <button
            type="button"
            className="latest-cmd-chip"
            onClick={() => setActivePage('history')}
            title="Xem toàn bộ lịch sử lệnh"
          >
            <span className={`status-pill ${String(latestCmd.status).toLowerCase()}`}>
              <i></i>
              {latestCmd.status}
            </span>
            <span className="mono">
              {latestCmd.command_type}
              {latestCmd.result_message ? ` · ${latestCmd.result_message}` : ''}
            </span>
            <small>{formatClockTime(latestCmd.finished_at || latestCmd.created_at)}</small>
          </button>
        )}
      </div>
    </div>
  );
}
