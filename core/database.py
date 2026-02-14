"""
Database layer with MySQL connection pooling and all database operations.
"""

import logging
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import mysql.connector
from mysql.connector import pooling, Error as MySQLError

from .config_loader import get_config
from .exceptions import DatabaseError

logger = logging.getLogger(__name__)


class Database:
    """MySQL database connection pool and operations."""

    def __init__(self, config: Dict[str, Any] = None):
        """
        Initialize database connection pool.

        Args:
            config: Database configuration dictionary. If None, loads from config.
        """
        if config is None:
            config_loader = get_config()
            config = config_loader.get_database_config()

        self.config = config
        self._pool = None
        self._initialize_pool()

    def _initialize_pool(self):
        """Initialize MySQL connection pool with retry logic."""
        max_retries = 3
        retry_delay = 2

        for attempt in range(max_retries):
            try:
                self._pool = pooling.MySQLConnectionPool(
                    pool_name=self.config.get('pool_name', 'traffic_monitor_pool'),
                    pool_size=self.config.get('pool_size', 5),
                    host=self.config['host'],
                    port=self.config.get('port', 3306),
                    database=self.config['database'],
                    user=self.config['user'],
                    password=self.config['password'],
                    autocommit=self.config.get('autocommit', False),
                    connect_timeout=self.config.get('connection_timeout', 30),
                    charset='utf8mb4',
                    collation='utf8mb4_unicode_ci'
                )
                logger.info("Database connection pool initialized successfully")
                return

            except MySQLError as e:
                logger.error(f"Failed to initialize connection pool (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    time.sleep(retry_delay * (2 ** attempt))
                else:
                    raise DatabaseError(f"Failed to initialize database connection pool after {max_retries} attempts: {e}")

    @contextmanager
    def get_connection(self):
        """
        Context manager for database connections.

        Usage:
            with db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM sites")

        Yields:
            MySQL connection object
        """
        connection = None
        try:
            connection = self._pool.get_connection()
            yield connection
            connection.commit()

        except MySQLError as e:
            if connection:
                connection.rollback()
            logger.error(f"Database error: {e}")
            raise DatabaseError(f"Database operation failed: {e}")

        finally:
            if connection and connection.is_connected():
                connection.close()

    def execute_query(self, query: str, params: tuple = None, fetch_one: bool = False, fetch_all: bool = True) -> Optional[List[Tuple]]:
        """
        Execute a SELECT query and return results.

        Args:
            query: SQL query string
            params: Query parameters tuple
            fetch_one: If True, return single row
            fetch_all: If True, return all rows

        Returns:
            Query results or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(query, params or ())

            if fetch_one:
                result = cursor.fetchone()
            elif fetch_all:
                result = cursor.fetchall()
            else:
                result = None

            cursor.close()
            return result

    def execute_update(self, query: str, params: tuple = None) -> int:
        """
        Execute an INSERT, UPDATE, or DELETE query.

        Args:
            query: SQL query string
            params: Query parameters tuple

        Returns:
            Number of affected rows
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params or ())
            affected_rows = cursor.rowcount
            cursor.close()
            return affected_rows

    def execute_many(self, query: str, params_list: List[tuple]) -> int:
        """
        Execute multiple INSERT/UPDATE queries efficiently.

        Args:
            query: SQL query string
            params_list: List of parameter tuples

        Returns:
            Number of affected rows
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.executemany(query, params_list)
            affected_rows = cursor.rowcount
            cursor.close()
            return affected_rows

    # Site operations

    def get_active_sites(self) -> List[Dict[str, Any]]:
        """
        Get all active sites from database.

        Returns:
            List of site dictionaries with id, domain, display_name, etc.
        """
        query = """
            SELECT id, domain, display_name, cloudflare_zone_id,
                   gsc_property_url, bing_site_url, active
            FROM sites
            WHERE active = TRUE
            ORDER BY domain
        """
        return self.execute_query(query)

    def get_site_by_domain(self, domain: str) -> Optional[Dict[str, Any]]:
        """
        Get site by domain name.

        Args:
            domain: Site domain

        Returns:
            Site dictionary or None
        """
        query = """
            SELECT id, domain, display_name, cloudflare_zone_id,
                   gsc_property_url, bing_site_url, active
            FROM sites
            WHERE domain = %s
        """
        return self.execute_query(query, (domain,), fetch_one=True)

    def insert_site(self, domain: str, display_name: str, cloudflare_zone_id: str = None,
                    gsc_property_url: str = None, bing_site_url: str = None) -> int:
        """
        Insert a new site.

        Args:
            domain: Site domain
            display_name: Human-readable site name
            cloudflare_zone_id: Cloudflare zone ID
            gsc_property_url: Google Search Console property URL
            bing_site_url: Bing Webmaster Tools site URL

        Returns:
            Inserted site ID
        """
        query = """
            INSERT INTO sites (domain, display_name, cloudflare_zone_id, gsc_property_url, bing_site_url)
            VALUES (%s, %s, %s, %s, %s)
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, (domain, display_name, cloudflare_zone_id, gsc_property_url, bing_site_url))
            site_id = cursor.lastrowid
            cursor.close()
            return site_id

    # Cloudflare metrics operations

    def store_cloudflare_metrics(self, site_id: int, metrics: List[Dict[str, Any]]) -> int:
        """
        Store Cloudflare metrics with upsert logic.

        Args:
            site_id: Site ID
            metrics: List of metric dictionaries with timestamp and values

        Returns:
            Number of rows inserted/updated
        """
        if not metrics:
            return 0

        query = """
            INSERT INTO cloudflare_metrics (
                site_id, metric_timestamp, requests, cached_requests, bandwidth_bytes,
                unique_visitors, threats_blocked, pageviews, status_2xx, status_3xx,
                status_4xx, status_5xx
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                requests = VALUES(requests),
                cached_requests = VALUES(cached_requests),
                bandwidth_bytes = VALUES(bandwidth_bytes),
                unique_visitors = VALUES(unique_visitors),
                threats_blocked = VALUES(threats_blocked),
                pageviews = VALUES(pageviews),
                status_2xx = VALUES(status_2xx),
                status_3xx = VALUES(status_3xx),
                status_4xx = VALUES(status_4xx),
                status_5xx = VALUES(status_5xx)
        """

        params_list = []
        for metric in metrics:
            params_list.append((
                site_id,
                metric['timestamp'],
                metric.get('requests', 0),
                metric.get('cached_requests', 0),
                metric.get('bandwidth_bytes', 0),
                metric.get('unique_visitors', 0),
                metric.get('threats_blocked', 0),
                metric.get('pageviews', 0),
                metric.get('status_2xx', 0),
                metric.get('status_3xx', 0),
                metric.get('status_4xx', 0),
                metric.get('status_5xx', 0)
            ))

        return self.execute_many(query, params_list)

    # Google Search Console metrics operations

    def store_gsc_metrics(self, site_id: int, metrics: List[Dict[str, Any]]) -> int:
        """
        Store GSC metrics with upsert logic.

        Args:
            site_id: Site ID
            metrics: List of metric dictionaries with date and values

        Returns:
            Number of rows inserted/updated
        """
        if not metrics:
            return 0

        query = """
            INSERT INTO gsc_metrics (
                site_id, metric_date, impressions, clicks, ctr, avg_position
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                impressions = VALUES(impressions),
                clicks = VALUES(clicks),
                ctr = VALUES(ctr),
                avg_position = VALUES(avg_position)
        """

        params_list = []
        for metric in metrics:
            params_list.append((
                site_id,
                metric['date'],
                metric.get('impressions', 0),
                metric.get('clicks', 0),
                metric.get('ctr', 0.0),
                metric.get('avg_position', 0.0)
            ))

        return self.execute_many(query, params_list)

    # Bing metrics operations

    def store_bing_metrics(self, site_id: int, metrics: List[Dict[str, Any]]) -> int:
        """
        Store Bing metrics with upsert logic.

        Args:
            site_id: Site ID
            metrics: List of metric dictionaries with date and values

        Returns:
            Number of rows inserted/updated
        """
        if not metrics:
            return 0

        query = """
            INSERT INTO bing_metrics (
                site_id, metric_date, impressions, clicks, ctr, avg_position,
                indexed_pages, crawl_errors
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                impressions = VALUES(impressions),
                clicks = VALUES(clicks),
                ctr = VALUES(ctr),
                avg_position = VALUES(avg_position),
                indexed_pages = VALUES(indexed_pages),
                crawl_errors = VALUES(crawl_errors)
        """

        params_list = []
        for metric in metrics:
            params_list.append((
                site_id,
                metric['date'],
                metric.get('impressions', 0),
                metric.get('clicks', 0),
                metric.get('ctr', 0.0),
                metric.get('avg_position', 0.0),
                metric.get('indexed_pages', 0),
                metric.get('crawl_errors', 0)
            ))

        return self.execute_many(query, params_list)

    # Historical data for anomaly detection

    def get_daily_metric_values(self, site_id: int, metric_name: str, days: int = 7) -> List[Tuple[datetime, float]]:
        """
        Get historical daily metric values for anomaly detection.

        Args:
            site_id: Site ID
            metric_name: Name of the metric (e.g., 'gsc_clicks', 'cf_total_requests')
            days: Number of days to look back

        Returns:
            List of (date, value) tuples
        """
        start_date = datetime.now().date() - timedelta(days=days)

        # Map metric names to table columns
        metric_map = {
            'gsc_clicks': ('daily_aggregates', 'gsc_clicks'),
            'gsc_impressions': ('daily_aggregates', 'gsc_impressions'),
            'cf_total_requests': ('daily_aggregates', 'cf_total_requests'),
            'cf_unique_visitors': ('daily_aggregates', 'cf_unique_visitors'),
            'cf_total_bandwidth_gb': ('daily_aggregates', 'cf_total_bandwidth_gb'),
            'bing_clicks': ('daily_aggregates', 'bing_clicks'),
            'bing_impressions': ('daily_aggregates', 'bing_impressions'),
            'bing_indexed_pages': ('daily_aggregates', 'bing_indexed_pages'),
            'bing_crawl_errors': ('bing_metrics', 'crawl_errors')
        }

        if metric_name not in metric_map:
            logger.warning(f"Unknown metric name: {metric_name}")
            return []

        table, column = metric_map[metric_name]

        if table == 'daily_aggregates':
            query = f"""
                SELECT aggregate_date, {column}
                FROM daily_aggregates
                WHERE site_id = %s AND aggregate_date >= %s
                ORDER BY aggregate_date
            """
        else:  # bing_metrics
            query = f"""
                SELECT metric_date, {column}
                FROM bing_metrics
                WHERE site_id = %s AND metric_date >= %s
                ORDER BY metric_date
            """

        results = self.execute_query(query, (site_id, start_date))
        return [(row['aggregate_date'] if 'aggregate_date' in row else row['metric_date'],
                 float(row[column]) if row[column] is not None else 0.0)
                for row in results]

    # Collection run tracking

    def start_collection_run(self) -> str:
        """
        Start a new collection run and return run ID.

        Returns:
            Run ID (UUID string)
        """
        run_id = str(uuid.uuid4())
        query = """
            INSERT INTO collection_runs (run_id, started_at, status)
            VALUES (%s, %s, 'running')
        """
        self.execute_update(query, (run_id, datetime.now()))
        return run_id

    def complete_collection_run(self, run_id: str, status: str, sites_attempted: int,
                                sites_succeeded: int, collectors_run: Dict[str, Any]):
        """
        Mark a collection run as complete.

        Args:
            run_id: Run ID
            status: Final status ('completed', 'partial', 'failed')
            sites_attempted: Number of sites attempted
            sites_succeeded: Number of sites that succeeded
            collectors_run: Dictionary of collector statistics
        """
        import json

        query = """
            UPDATE collection_runs
            SET completed_at = %s, status = %s, sites_attempted = %s,
                sites_succeeded = %s, collectors_run = %s
            WHERE run_id = %s
        """
        self.execute_update(query, (
            datetime.now(), status, sites_attempted, sites_succeeded,
            json.dumps(collectors_run), run_id
        ))

    def record_collection_attempt(self, run_id: str, site_id: int, collector_name: str,
                                  status: str, data_points_collected: int = 0,
                                  error_code: str = None, error_message: str = None,
                                  retry_count: int = 0):
        """
        Record a collection attempt for a specific collector.

        Args:
            run_id: Run ID
            site_id: Site ID
            collector_name: Name of the collector ('cloudflare', 'gsc', 'bing')
            status: Status ('success', 'failed', 'partial')
            data_points_collected: Number of data points collected
            error_code: Error code if failed
            error_message: Error message if failed
            retry_count: Number of retries attempted
        """
        query = """
            INSERT INTO collection_attempts (
                run_id, site_id, collector_name, attempted_at, completed_at,
                status, data_points_collected, error_code, error_message, retry_count
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        self.execute_update(query, (
            run_id, site_id, collector_name, datetime.now(), datetime.now(),
            status, data_points_collected, error_code, error_message, retry_count
        ))

    # Anomaly operations

    def insert_anomaly(self, site_id: int, anomaly_date: datetime, metric_name: str,
                       metric_value: float, expected_value: float, deviation_pct: float,
                       severity: str, anomaly_type: str) -> int:
        """
        Insert a detected anomaly.

        Args:
            site_id: Site ID
            anomaly_date: Date/time of the anomaly
            metric_name: Name of the metric
            metric_value: Actual value
            expected_value: Expected value
            deviation_pct: Deviation percentage
            severity: Severity level ('low', 'medium', 'high', 'critical')
            anomaly_type: Type of anomaly ('drop', 'spike', 'trend_break', 'missing_data')

        Returns:
            Anomaly ID
        """
        query = """
            INSERT INTO anomalies (
                site_id, detected_at, anomaly_date, metric_name, metric_value,
                expected_value, deviation_pct, severity, anomaly_type, status
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'new')
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, (
                site_id, datetime.now(), anomaly_date, metric_name, metric_value,
                expected_value, deviation_pct, severity, anomaly_type
            ))
            anomaly_id = cursor.lastrowid
            cursor.close()
            return anomaly_id

    def get_recent_anomalies(self, site_id: int = None, hours: int = 24,
                             min_severity: str = None) -> List[Dict[str, Any]]:
        """
        Get recent anomalies.

        Args:
            site_id: Filter by site ID (None for all sites)
            hours: Look back hours
            min_severity: Minimum severity ('low', 'medium', 'high', 'critical')

        Returns:
            List of anomaly dictionaries
        """
        severity_order = {'low': 1, 'medium': 2, 'high': 3, 'critical': 4}

        query = """
            SELECT a.*, s.domain, s.display_name
            FROM anomalies a
            JOIN sites s ON a.site_id = s.id
            WHERE a.detected_at >= DATE_SUB(NOW(), INTERVAL %s HOUR)
        """
        params = [hours]

        if site_id is not None:
            query += " AND a.site_id = %s"
            params.append(site_id)

        if min_severity:
            min_level = severity_order.get(min_severity, 1)
            severities = [sev for sev, level in severity_order.items() if level >= min_level]
            placeholders = ','.join(['%s'] * len(severities))
            query += f" AND a.severity IN ({placeholders})"
            params.extend(severities)

        query += " ORDER BY a.detected_at DESC, a.severity DESC"

        return self.execute_query(query, tuple(params))

    def check_alert_sent_recently(self, site_id: int, metric_name: str, hours: int = 24) -> bool:
        """
        Check if an alert was sent recently for the same metric.

        Args:
            site_id: Site ID
            metric_name: Metric name
            hours: Deduplication window in hours

        Returns:
            True if alert was sent recently
        """
        query = """
            SELECT COUNT(*) as count
            FROM alert_history ah
            JOIN anomalies a ON ah.anomaly_id = a.id
            WHERE a.site_id = %s
              AND a.metric_name = %s
              AND ah.sent_at >= DATE_SUB(NOW(), INTERVAL %s HOUR)
              AND ah.status = 'sent'
        """
        result = self.execute_query(query, (site_id, metric_name, hours), fetch_one=True)
        return result['count'] > 0 if result else False

    def record_alert_sent(self, anomaly_id: int, alert_type: str, recipient: str, status: str = 'sent'):
        """
        Record that an alert was sent.

        Args:
            anomaly_id: Anomaly ID
            alert_type: Type of alert ('email', 'slack', etc.)
            recipient: Alert recipient
            status: Status ('sent', 'failed', 'suppressed')
        """
        query = """
            INSERT INTO alert_history (anomaly_id, alert_type, recipient, sent_at, status)
            VALUES (%s, %s, %s, %s, %s)
        """
        self.execute_update(query, (anomaly_id, alert_type, recipient, datetime.now(), status))

    # Daily aggregates

    def store_daily_aggregate(self, site_id: int, aggregate_date: datetime,
                              cf_total_requests: int = 0, cf_total_bandwidth_gb: float = 0.0,
                              cf_unique_visitors: int = 0, gsc_impressions: int = 0,
                              gsc_clicks: int = 0, bing_impressions: int = 0,
                              bing_clicks: int = 0, bing_indexed_pages: int = 0,
                              data_completeness: float = 100.0):
        """
        Store or update daily aggregate data.

        Args:
            site_id: Site ID
            aggregate_date: Date of aggregation
            ... various metrics ...
            data_completeness: Data completeness percentage (0-100)
        """
        query = """
            INSERT INTO daily_aggregates (
                site_id, aggregate_date, cf_total_requests, cf_total_bandwidth_gb,
                cf_unique_visitors, gsc_impressions, gsc_clicks, bing_impressions,
                bing_clicks, bing_indexed_pages, data_completeness
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                cf_total_requests = VALUES(cf_total_requests),
                cf_total_bandwidth_gb = VALUES(cf_total_bandwidth_gb),
                cf_unique_visitors = VALUES(cf_unique_visitors),
                gsc_impressions = VALUES(gsc_impressions),
                gsc_clicks = VALUES(gsc_clicks),
                bing_impressions = VALUES(bing_impressions),
                bing_clicks = VALUES(bing_clicks),
                bing_indexed_pages = VALUES(bing_indexed_pages),
                data_completeness = VALUES(data_completeness)
        """
        self.execute_update(query, (
            site_id, aggregate_date, cf_total_requests, cf_total_bandwidth_gb,
            cf_unique_visitors, gsc_impressions, gsc_clicks, bing_impressions,
            bing_clicks, bing_indexed_pages, data_completeness
        ))

    def get_daily_aggregates(self, site_id: int, start_date: datetime, end_date: datetime = None) -> List[Dict[str, Any]]:
        """
        Get daily aggregates for a site.

        Args:
            site_id: Site ID
            start_date: Start date
            end_date: End date (defaults to today)

        Returns:
            List of daily aggregate dictionaries
        """
        if end_date is None:
            end_date = datetime.now().date()

        query = """
            SELECT *
            FROM daily_aggregates
            WHERE site_id = %s
              AND aggregate_date >= %s
              AND aggregate_date <= %s
            ORDER BY aggregate_date DESC
        """
        return self.execute_query(query, (site_id, start_date, end_date))


# Singleton instance
_database = None


def get_database(config: Dict[str, Any] = None) -> Database:
    """
    Get or create the singleton database instance.

    Args:
        config: Database configuration (only used on first call)

    Returns:
        Database instance
    """
    global _database
    if _database is None:
        _database = Database(config)
    return _database
