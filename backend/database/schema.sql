-- Schema MySQL cho hệ thống giám sát LAN (TV4).
-- Quy ước: InnoDB, utf8mb4, thời gian UTC kiểu DATETIME(3),
-- dung lượng lưu theo BYTE đúng với protocol/messages.md.
-- Chạy bằng: python -m backend.database.init_db

CREATE TABLE IF NOT EXISTS auth_users (
    user_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    username       VARCHAR(64)     NOT NULL,
    password_hash  VARCHAR(255)    NOT NULL,
    role           VARCHAR(20)     NOT NULL,
    is_active      TINYINT(1)      NOT NULL DEFAULT 1,
    created_at     DATETIME(3)     NOT NULL,
    PRIMARY KEY (user_id),
    UNIQUE KEY uq_auth_users_username (username),
    INDEX idx_auth_users_role_active (role, is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS auth_sessions (
    session_hash  CHAR(64)        NOT NULL,
    user_id       BIGINT UNSIGNED NOT NULL,
    csrf_token    VARCHAR(64)     NOT NULL,
    created_at    DATETIME(3)    NOT NULL,
    expires_at    DATETIME(3)    NOT NULL,
    revoked_at    DATETIME(3)    NULL,
    PRIMARY KEY (session_hash),
    INDEX idx_auth_sessions_expiry (expires_at),
    INDEX idx_auth_sessions_user (user_id),
    CONSTRAINT fk_auth_sessions_user FOREIGN KEY (user_id)
        REFERENCES auth_users (user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS remote_sessions (
    session_id      CHAR(36)        NOT NULL,
    actor_user_id   BIGINT UNSIGNED NOT NULL,
    client_id       VARCHAR(100)    NOT NULL,
    status          VARCHAR(20)     NOT NULL,
    started_at      DATETIME(3)     NOT NULL,
    expires_at      DATETIME(3)     NOT NULL,
    ended_at        DATETIME(3)     NULL,
    end_reason      VARCHAR(64)     NULL,
    PRIMARY KEY (session_id),
    INDEX idx_remote_sessions_actor (actor_user_id, started_at),
    INDEX idx_remote_sessions_client (client_id, started_at),
    INDEX idx_remote_sessions_expiry (status, expires_at),
    CONSTRAINT fk_remote_sessions_actor FOREIGN KEY (actor_user_id)
        REFERENCES auth_users (user_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS remote_audit_events (
    audit_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    session_id      CHAR(36)        NULL,
    actor_user_id   BIGINT UNSIGNED NOT NULL,
    client_id       VARCHAR(100)    NOT NULL,
    action          VARCHAR(40)     NOT NULL,
    target_path     VARCHAR(1024)   NULL,
    outcome         VARCHAR(32)     NOT NULL,
    file_size       BIGINT UNSIGNED NULL,
    occurred_at     DATETIME(3)     NOT NULL,
    PRIMARY KEY (audit_id),
    INDEX idx_remote_audit_session (session_id, occurred_at),
    INDEX idx_remote_audit_actor (actor_user_id, occurred_at),
    CONSTRAINT fk_remote_audit_session FOREIGN KEY (session_id)
        REFERENCES remote_sessions (session_id) ON DELETE SET NULL,
    CONSTRAINT fk_remote_audit_actor FOREIGN KEY (actor_user_id)
        REFERENCES auth_users (user_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS clients (
    client_id     VARCHAR(100)    NOT NULL,
    mac_address   VARCHAR(32)     NULL,
    hostname      VARCHAR(255)    NOT NULL,
    ip_address    VARCHAR(45)     NULL,
    network_name  VARCHAR(100)    NULL,
    os_name       VARCHAR(255)    NULL,
    cpu_name      VARCHAR(255)    NULL,
    cpu_cores     INT             NULL,
    cpu_threads   INT             NULL,
    ram_total     BIGINT UNSIGNED NULL,
    disk_total    BIGINT UNSIGNED NULL,
    boot_time     DATETIME(3)     NULL,
    status        VARCHAR(20)     NOT NULL DEFAULT 'Offline',
    first_seen    DATETIME(3)     NOT NULL,
    last_seen     DATETIME(3)     NULL,
    updated_at    DATETIME(3)     NOT NULL,
    PRIMARY KEY (client_id),
    INDEX idx_clients_status (status),
    INDEX idx_clients_last_seen (last_seen)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS client_metrics (
    metric_id       BIGINT          NOT NULL AUTO_INCREMENT,
    client_id       VARCHAR(100)    NOT NULL,
    cpu_usage       DOUBLE          NULL,
    ram_used        BIGINT UNSIGNED NULL,
    ram_free        BIGINT UNSIGNED NULL,
    ram_usage       DOUBLE          NULL,
    disk_used       BIGINT UNSIGNED NULL,
    disk_free       BIGINT UNSIGNED NULL,
    disk_usage      DOUBLE          NULL,
    uptime_seconds  BIGINT UNSIGNED NULL,
    collected_at    DATETIME(3)     NOT NULL,
    received_at     DATETIME(3)     NOT NULL,
    PRIMARY KEY (metric_id),
    UNIQUE KEY uq_client_metrics_client_id (client_id),
    INDEX idx_metrics_client_time (client_id, collected_at),
    CONSTRAINT fk_metrics_client FOREIGN KEY (client_id)
        REFERENCES clients (client_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS commands (
    command_id      VARCHAR(64)  NOT NULL,
    client_id       VARCHAR(100) NOT NULL,
    command_type    VARCHAR(50)  NOT NULL,
    parameter       TEXT         NULL,
    status          VARCHAR(20)  NOT NULL DEFAULT 'PENDING',
    result_message  TEXT         NULL,
    exit_code       INT          NULL,
    created_at      DATETIME(3)  NOT NULL,
    completed_at    DATETIME(3)  NULL,
    PRIMARY KEY (command_id),
    INDEX idx_commands_status (status),
    INDEX idx_commands_created (created_at),
    INDEX idx_commands_client (client_id),
    CONSTRAINT fk_commands_client FOREIGN KEY (client_id)
        REFERENCES clients (client_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE OR REPLACE VIEW v_client_metrics_readable AS
SELECT
    m.metric_id,
    m.client_id,
    c.hostname,
    ROUND(m.cpu_usage, 1) AS `CPU sử dụng (%)`,
    ROUND(m.ram_used / 1073741824, 2) AS `RAM đã dùng (GiB)`,
    ROUND(m.ram_free / 1073741824, 2) AS `RAM khả dụng (GiB)`,
    ROUND(c.ram_total / 1073741824, 2) AS `RAM tổng (GiB)`,
    ROUND(m.ram_usage, 1) AS `RAM sử dụng (%)`,
    ROUND(m.disk_used / 1099511627776, 2) AS `Disk đã dùng (TiB)`,
    ROUND(m.disk_free / 1099511627776, 2) AS `Disk còn trống (TiB)`,
    ROUND(c.disk_total / 1099511627776, 2) AS `Disk tổng (TiB)`,
    ROUND(m.disk_usage, 1) AS `Disk sử dụng (%)`,
    CONCAT(
        FLOOR(m.uptime_seconds / 86400), ' ngày ',
        FLOOR(MOD(m.uptime_seconds, 86400) / 3600), ' giờ ',
        FLOOR(MOD(m.uptime_seconds, 3600) / 60), ' phút ',
        MOD(m.uptime_seconds, 60), ' giây'
    ) AS `Uptime`,
    DATE_FORMAT(DATE_ADD(m.collected_at, INTERVAL 7 HOUR), '%d/%m/%Y %H:%i:%s')
        AS `Thu thập lúc (UTC+7)`,
    DATE_FORMAT(DATE_ADD(m.received_at, INTERVAL 7 HOUR), '%d/%m/%Y %H:%i:%s')
        AS `Server nhận lúc (UTC+7)`
FROM client_metrics AS m
INNER JOIN clients AS c ON c.client_id = m.client_id;

CREATE OR REPLACE VIEW v_clients_readable AS
SELECT
    client_id AS `Mã máy`,
    hostname AS `Tên máy`,
    ip_address AS `Địa chỉ IP`,
    mac_address AS `Địa chỉ MAC`,
    CASE status
        WHEN 'Online' THEN 'Đang hoạt động'
        WHEN 'Offline' THEN 'Ngoại tuyến'
        ELSE status
    END AS `Trạng thái`,
    os_name AS `Hệ điều hành`,
    cpu_name AS `Bộ xử lý`,
    cpu_cores AS `Số nhân CPU`,
    cpu_threads AS `Số luồng CPU`,
    ROUND(ram_total / 1073741824, 2) AS `RAM tổng (GiB)`,
    ROUND(disk_total / 1099511627776, 2) AS `Disk tổng (TiB)`,
    DATE_FORMAT(DATE_ADD(boot_time, INTERVAL 7 HOUR), '%d/%m/%Y %H:%i:%s')
        AS `Khởi động lúc (UTC+7)`,
    DATE_FORMAT(DATE_ADD(first_seen, INTERVAL 7 HOUR), '%d/%m/%Y %H:%i:%s')
        AS `Ghi nhận lần đầu (UTC+7)`,
    DATE_FORMAT(DATE_ADD(last_seen, INTERVAL 7 HOUR), '%d/%m/%Y %H:%i:%s')
        AS `Hoạt động gần nhất (UTC+7)`,
    DATE_FORMAT(DATE_ADD(updated_at, INTERVAL 7 HOUR), '%d/%m/%Y %H:%i:%s')
        AS `Cập nhật lúc (UTC+7)`
FROM clients;

CREATE OR REPLACE VIEW v_commands_readable AS
SELECT
    cmd.command_id AS `Mã lệnh`,
    cmd.client_id AS `Mã máy`,
    c.hostname AS `Tên máy`,
    cmd.command_type AS `Loại lệnh`,
    CASE cmd.status
        WHEN 'PENDING' THEN 'Đang chờ'
        WHEN 'SUCCESS' THEN 'Thành công'
        WHEN 'FAILED' THEN 'Thất bại'
        ELSE cmd.status
    END AS `Trạng thái`,
    cmd.parameter AS `Tham số`,
    cmd.result_message AS `Kết quả`,
    cmd.exit_code AS `Mã thoát`,
    DATE_FORMAT(DATE_ADD(cmd.created_at, INTERVAL 7 HOUR), '%d/%m/%Y %H:%i:%s')
        AS `Tạo lúc (UTC+7)`,
    DATE_FORMAT(DATE_ADD(cmd.completed_at, INTERVAL 7 HOUR), '%d/%m/%Y %H:%i:%s')
        AS `Hoàn tất lúc (UTC+7)`
FROM commands AS cmd
INNER JOIN clients AS c ON c.client_id = cmd.client_id;
