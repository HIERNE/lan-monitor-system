-- Schema MySQL cho hệ thống giám sát LAN (TV4).
-- Quy ước: InnoDB, utf8mb4, thời gian UTC kiểu DATETIME(3),
-- dung lượng lưu theo BYTE đúng với protocol/messages.md.
-- Chạy bằng: python -m backend.database.init_db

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
