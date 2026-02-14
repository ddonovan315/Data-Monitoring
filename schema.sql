-- Traffic Monitor Database Schema
-- MySQL 8.0+

-- Sites table
CREATE TABLE IF NOT EXISTS sites (
    id INT AUTO_INCREMENT PRIMARY KEY,
    domain VARCHAR(255) NOT NULL UNIQUE,
    display_name VARCHAR(255) NOT NULL,
    cloudflare_zone_id VARCHAR(255),
    gsc_property_url VARCHAR(255),
    bing_site_url VARCHAR(255),
    active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_domain (domain),
    INDEX idx_active (active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Cloudflare hourly metrics
CREATE TABLE IF NOT EXISTS cloudflare_metrics (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    site_id INT NOT NULL,
    metric_timestamp DATETIME NOT NULL,
    requests INT DEFAULT 0,
    cached_requests INT DEFAULT 0,
    bandwidth_bytes BIGINT DEFAULT 0,
    unique_visitors INT DEFAULT 0,
    threats_blocked INT DEFAULT 0,
    pageviews INT DEFAULT 0,
    status_2xx INT DEFAULT 0,
    status_3xx INT DEFAULT 0,
    status_4xx INT DEFAULT 0,
    status_5xx INT DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY unique_metric (site_id, metric_timestamp),
    INDEX idx_site_timestamp (site_id, metric_timestamp),
    FOREIGN KEY (site_id) REFERENCES sites(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Google Search Console daily metrics
CREATE TABLE IF NOT EXISTS gsc_metrics (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    site_id INT NOT NULL,
    metric_date DATE NOT NULL,
    impressions INT DEFAULT 0,
    clicks INT DEFAULT 0,
    ctr DECIMAL(10, 4) DEFAULT 0.0,
    avg_position DECIMAL(10, 2) DEFAULT 0.0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY unique_metric (site_id, metric_date),
    INDEX idx_site_date (site_id, metric_date),
    FOREIGN KEY (site_id) REFERENCES sites(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Bing Webmaster Tools daily metrics
CREATE TABLE IF NOT EXISTS bing_metrics (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    site_id INT NOT NULL,
    metric_date DATE NOT NULL,
    impressions INT DEFAULT 0,
    clicks INT DEFAULT 0,
    ctr DECIMAL(10, 4) DEFAULT 0.0,
    avg_position DECIMAL(10, 2) DEFAULT 0.0,
    indexed_pages INT DEFAULT 0,
    crawl_errors INT DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY unique_metric (site_id, metric_date),
    INDEX idx_site_date (site_id, metric_date),
    FOREIGN KEY (site_id) REFERENCES sites(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Daily aggregates (rollup table)
CREATE TABLE IF NOT EXISTS daily_aggregates (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    site_id INT NOT NULL,
    aggregate_date DATE NOT NULL,
    cf_total_requests INT DEFAULT 0,
    cf_total_bandwidth_gb DECIMAL(12, 2) DEFAULT 0.0,
    cf_unique_visitors INT DEFAULT 0,
    gsc_impressions INT DEFAULT 0,
    gsc_clicks INT DEFAULT 0,
    bing_impressions INT DEFAULT 0,
    bing_clicks INT DEFAULT 0,
    bing_indexed_pages INT DEFAULT 0,
    data_completeness DECIMAL(5, 2) DEFAULT 0.0,
    total_organic_clicks INT GENERATED ALWAYS AS (gsc_clicks + bing_clicks) STORED,
    total_organic_impressions INT GENERATED ALWAYS AS (gsc_impressions + bing_impressions) STORED,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY unique_aggregate (site_id, aggregate_date),
    INDEX idx_site_date (site_id, aggregate_date),
    INDEX idx_date (aggregate_date),
    FOREIGN KEY (site_id) REFERENCES sites(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Anomalies
CREATE TABLE IF NOT EXISTS anomalies (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    site_id INT NOT NULL,
    detected_at TIMESTAMP NOT NULL,
    anomaly_date DATE NOT NULL,
    metric_name VARCHAR(100) NOT NULL,
    metric_value DECIMAL(15, 2) NOT NULL,
    expected_value DECIMAL(15, 2) NOT NULL,
    deviation_pct DECIMAL(10, 2) NOT NULL,
    severity ENUM('low', 'medium', 'high', 'critical') NOT NULL,
    anomaly_type ENUM('drop', 'spike', 'trend_break', 'missing_data', 'indexing_drop') NOT NULL,
    status ENUM('new', 'acknowledged', 'resolved') DEFAULT 'new',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_site_severity (site_id, severity),
    INDEX idx_detected_at (detected_at),
    INDEX idx_status (status),
    INDEX idx_metric (metric_name),
    FOREIGN KEY (site_id) REFERENCES sites(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Alert history (for deduplication)
CREATE TABLE IF NOT EXISTS alert_history (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    anomaly_id BIGINT NOT NULL,
    alert_type ENUM('email', 'slack', 'sms') NOT NULL,
    recipient VARCHAR(255) NOT NULL,
    sent_at TIMESTAMP NOT NULL,
    status ENUM('sent', 'failed', 'suppressed') DEFAULT 'sent',
    INDEX idx_anomaly (anomaly_id),
    INDEX idx_sent_at (sent_at),
    FOREIGN KEY (anomaly_id) REFERENCES anomalies(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Collection runs (system health tracking)
CREATE TABLE IF NOT EXISTS collection_runs (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    run_id VARCHAR(36) NOT NULL UNIQUE,
    started_at TIMESTAMP NOT NULL,
    completed_at TIMESTAMP,
    status ENUM('running', 'completed', 'partial', 'failed') DEFAULT 'running',
    sites_attempted INT DEFAULT 0,
    sites_succeeded INT DEFAULT 0,
    collectors_run JSON,
    INDEX idx_run_id (run_id),
    INDEX idx_started_at (started_at),
    INDEX idx_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Collection attempts (per-collector tracking)
CREATE TABLE IF NOT EXISTS collection_attempts (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    run_id VARCHAR(36) NOT NULL,
    site_id INT NOT NULL,
    collector_name ENUM('cloudflare', 'gsc', 'bing') NOT NULL,
    attempted_at TIMESTAMP NOT NULL,
    completed_at TIMESTAMP,
    status ENUM('success', 'failed', 'partial') NOT NULL,
    data_points_collected INT DEFAULT 0,
    error_code VARCHAR(50),
    error_message TEXT,
    retry_count INT DEFAULT 0,
    INDEX idx_run_id (run_id),
    INDEX idx_site_collector (site_id, collector_name),
    INDEX idx_status (status),
    INDEX idx_attempted_at (attempted_at),
    FOREIGN KEY (site_id) REFERENCES sites(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
