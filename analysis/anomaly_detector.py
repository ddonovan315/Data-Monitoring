"""
Anomaly detection system for traffic metrics.

Implements multiple detection algorithms:
1. Threshold detection - Compare vs previous day (>50% drop/spike)
2. Rolling average detection - Z-score based on 7-day average
3. Indexing anomalies - Detect indexing drops and crawl error spikes
"""

import logging
import statistics
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from core import get_database, get_config
from core.exceptions import TrafficMonitorError

logger = logging.getLogger(__name__)


class AnomalyDetector:
    """Detect anomalies in traffic metrics."""

    def __init__(self):
        """Initialize anomaly detector."""
        self.config = get_config()
        self.db = get_database()

        # Get anomaly detection config
        detection_config = self.config.get_anomaly_detection_config()

        self.enabled = detection_config.get('enabled', True)
        self.threshold_drop_pct = detection_config.get('threshold_drop_pct', 50.0)
        self.threshold_spike_pct = detection_config.get('threshold_spike_pct', 200.0)
        self.rolling_window_days = detection_config.get('rolling_window_days', 7)
        self.sigma_threshold = detection_config.get('sigma_threshold', 2.5)
        self.indexing_drop_threshold = detection_config.get('indexing_drop_threshold_pct', 10.0)
        self.crawl_error_spike_multiplier = detection_config.get('crawl_error_spike_multiplier', 2.0)
        self.min_data_points = detection_config.get('min_data_points', 3)
        self.deduplication_hours = detection_config.get('alert_deduplication_hours', 24)
        self.metrics_to_monitor = detection_config.get('metrics_to_monitor', [
            'gsc_clicks', 'cf_total_requests', 'bing_indexed_pages',
            'gsc_impressions', 'cf_unique_visitors', 'bing_crawl_errors'
        ])

    def detect_anomalies_for_all_sites(self) -> List[Dict]:
        """
        Run anomaly detection for all active sites.

        Returns:
            List of detected anomalies
        """
        if not self.enabled:
            logger.info("Anomaly detection is disabled")
            return []

        logger.info("Starting anomaly detection for all sites")

        all_anomalies = []

        # Get all active sites
        sites = self.db.get_active_sites()

        for site in sites:
            site_id = site['id']
            site_domain = site['domain']

            logger.info(f"Checking anomalies for {site_domain}")

            try:
                anomalies = self.detect_anomalies_for_site(site_id, site_domain)
                all_anomalies.extend(anomalies)

            except Exception as e:
                logger.error(f"Error detecting anomalies for {site_domain}: {e}")

        logger.info(f"Total anomalies detected: {len(all_anomalies)}")

        return all_anomalies

    def detect_anomalies_for_site(self, site_id: int, site_domain: str) -> List[Dict]:
        """
        Detect anomalies for a specific site.

        Args:
            site_id: Site ID
            site_domain: Site domain name

        Returns:
            List of detected anomalies
        """
        anomalies = []

        # Check each metric
        for metric_name in self.metrics_to_monitor:
            try:
                metric_anomalies = self._check_metric_anomalies(
                    site_id, site_domain, metric_name
                )
                anomalies.extend(metric_anomalies)

            except Exception as e:
                logger.error(f"Error checking {metric_name} for {site_domain}: {e}")

        return anomalies

    def _check_metric_anomalies(self, site_id: int, site_domain: str,
                                metric_name: str) -> List[Dict]:
        """
        Check for anomalies in a specific metric.

        Args:
            site_id: Site ID
            site_domain: Site domain name
            metric_name: Name of the metric to check

        Returns:
            List of detected anomalies
        """
        anomalies = []

        # Get historical data
        historical_data = self.db.get_daily_metric_values(
            site_id, metric_name, days=self.rolling_window_days + 1
        )

        if len(historical_data) < self.min_data_points:
            logger.debug(f"Not enough data for {metric_name} on {site_domain}")
            return anomalies

        # Extract dates and values
        dates = [item[0] for item in historical_data]
        values = [item[1] for item in historical_data]

        if not values or all(v == 0 for v in values):
            logger.debug(f"No data or all zeros for {metric_name} on {site_domain}")
            return anomalies

        # Get current (most recent) value
        current_date = dates[-1]
        current_value = values[-1]

        # Algorithm 1: Threshold detection (compare vs yesterday)
        if len(values) >= 2:
            threshold_anomaly = self._threshold_detection(
                site_id, site_domain, metric_name, current_date,
                current_value, values[-2]
            )
            if threshold_anomaly:
                anomalies.append(threshold_anomaly)

        # Algorithm 2: Rolling average detection (z-score)
        if len(values) >= self.min_data_points:
            rolling_anomaly = self._rolling_average_detection(
                site_id, site_domain, metric_name, current_date,
                current_value, values[:-1]  # Exclude current value from baseline
            )
            if rolling_anomaly:
                # Only add if not already detected by threshold method
                if not any(a['metric_name'] == metric_name for a in anomalies):
                    anomalies.append(rolling_anomaly)

        # Algorithm 3: Indexing anomalies (special handling)
        if metric_name == 'bing_indexed_pages':
            indexing_anomaly = self._indexing_drop_detection(
                site_id, site_domain, current_date, current_value, values[-2] if len(values) >= 2 else 0
            )
            if indexing_anomaly:
                anomalies.append(indexing_anomaly)

        elif metric_name == 'bing_crawl_errors':
            crawl_anomaly = self._crawl_error_spike_detection(
                site_id, site_domain, current_date, current_value, values[:-1]
            )
            if crawl_anomaly:
                anomalies.append(crawl_anomaly)

        return anomalies

    def _threshold_detection(self, site_id: int, site_domain: str, metric_name: str,
                            current_date: datetime, current_value: float,
                            previous_value: float) -> Optional[Dict]:
        """
        Threshold-based anomaly detection (compare vs yesterday).

        Args:
            site_id: Site ID
            site_domain: Site domain
            metric_name: Metric name
            current_date: Current date
            current_value: Current metric value
            previous_value: Previous day's value

        Returns:
            Anomaly dictionary or None
        """
        if previous_value == 0:
            return None

        # Calculate percentage change
        pct_change = ((current_value - previous_value) / previous_value) * 100

        # Check for significant drop
        if pct_change <= -self.threshold_drop_pct:
            severity = self._calculate_severity(abs(pct_change))
            anomaly_type = 'drop'

            # Check for alert deduplication
            if not self._should_send_alert(site_id, metric_name, severity):
                logger.info(f"Suppressing duplicate alert for {metric_name} on {site_domain}")
                return None

            anomaly = {
                'site_id': site_id,
                'site_domain': site_domain,
                'metric_name': metric_name,
                'anomaly_date': current_date,
                'metric_value': current_value,
                'expected_value': previous_value,
                'deviation_pct': pct_change,
                'severity': severity,
                'anomaly_type': anomaly_type,
                'detection_method': 'threshold'
            }

            logger.warning(
                f"Threshold anomaly detected: {site_domain} - {metric_name} "
                f"dropped {abs(pct_change):.1f}% (from {previous_value:.0f} to {current_value:.0f})"
            )

            return anomaly

        # Check for significant spike
        elif pct_change >= self.threshold_spike_pct:
            # Spikes are usually good, but log them anyway
            logger.info(
                f"Spike detected: {site_domain} - {metric_name} "
                f"increased {pct_change:.1f}% (from {previous_value:.0f} to {current_value:.0f})"
            )
            # Don't return spike anomalies unless it's crawl errors

        return None

    def _rolling_average_detection(self, site_id: int, site_domain: str, metric_name: str,
                                   current_date: datetime, current_value: float,
                                   historical_values: List[float]) -> Optional[Dict]:
        """
        Rolling average anomaly detection using z-score.

        Args:
            site_id: Site ID
            site_domain: Site domain
            metric_name: Metric name
            current_date: Current date
            current_value: Current metric value
            historical_values: List of historical values

        Returns:
            Anomaly dictionary or None
        """
        if len(historical_values) < self.min_data_points:
            return None

        # Calculate mean and standard deviation
        mean = statistics.mean(historical_values)

        if len(historical_values) < 2:
            return None

        stdev = statistics.stdev(historical_values)

        if stdev == 0:
            return None

        # Calculate z-score
        z_score = (current_value - mean) / stdev

        # Check if z-score exceeds threshold (negative z-score = drop)
        if z_score <= -self.sigma_threshold:
            deviation_pct = ((current_value - mean) / mean) * 100 if mean > 0 else 0
            severity = self._calculate_severity_from_zscore(abs(z_score))

            # Check for alert deduplication
            if not self._should_send_alert(site_id, metric_name, severity):
                logger.info(f"Suppressing duplicate alert for {metric_name} on {site_domain}")
                return None

            anomaly = {
                'site_id': site_id,
                'site_domain': site_domain,
                'metric_name': metric_name,
                'anomaly_date': current_date,
                'metric_value': current_value,
                'expected_value': mean,
                'deviation_pct': deviation_pct,
                'severity': severity,
                'anomaly_type': 'trend_break',
                'detection_method': 'rolling_average',
                'z_score': z_score
            }

            logger.warning(
                f"Rolling average anomaly detected: {site_domain} - {metric_name} "
                f"z-score={z_score:.2f}, deviation={deviation_pct:.1f}% "
                f"(current={current_value:.0f}, mean={mean:.0f})"
            )

            return anomaly

        return None

    def _indexing_drop_detection(self, site_id: int, site_domain: str,
                                current_date: datetime, current_value: float,
                                previous_value: float) -> Optional[Dict]:
        """
        Detect drops in indexed pages.

        Args:
            site_id: Site ID
            site_domain: Site domain
            current_date: Current date
            current_value: Current indexed pages count
            previous_value: Previous indexed pages count

        Returns:
            Anomaly dictionary or None
        """
        if previous_value == 0:
            return None

        pct_change = ((current_value - previous_value) / previous_value) * 100

        # Alert on >10% drop in indexed pages
        if pct_change <= -self.indexing_drop_threshold:
            severity = 'high' if abs(pct_change) >= 25 else 'medium'

            # Check for alert deduplication
            if not self._should_send_alert(site_id, 'bing_indexed_pages', severity):
                return None

            anomaly = {
                'site_id': site_id,
                'site_domain': site_domain,
                'metric_name': 'bing_indexed_pages',
                'anomaly_date': current_date,
                'metric_value': current_value,
                'expected_value': previous_value,
                'deviation_pct': pct_change,
                'severity': severity,
                'anomaly_type': 'indexing_drop',
                'detection_method': 'indexing'
            }

            logger.warning(
                f"Indexing drop detected: {site_domain} - indexed pages "
                f"dropped {abs(pct_change):.1f}% (from {previous_value:.0f} to {current_value:.0f})"
            )

            return anomaly

        return None

    def _crawl_error_spike_detection(self, site_id: int, site_domain: str,
                                    current_date: datetime, current_value: float,
                                    historical_values: List[float]) -> Optional[Dict]:
        """
        Detect spikes in crawl errors.

        Args:
            site_id: Site ID
            site_domain: Site domain
            current_date: Current date
            current_value: Current crawl errors count
            historical_values: Historical crawl error counts

        Returns:
            Anomaly dictionary or None
        """
        if not historical_values or current_value == 0:
            return None

        avg_errors = statistics.mean(historical_values)

        # Alert if errors spike >2x average
        if current_value > avg_errors * self.crawl_error_spike_multiplier:
            severity = 'high' if current_value > avg_errors * 5 else 'medium'

            # Check for alert deduplication
            if not self._should_send_alert(site_id, 'bing_crawl_errors', severity):
                return None

            anomaly = {
                'site_id': site_id,
                'site_domain': site_domain,
                'metric_name': 'bing_crawl_errors',
                'anomaly_date': current_date,
                'metric_value': current_value,
                'expected_value': avg_errors,
                'deviation_pct': ((current_value - avg_errors) / avg_errors * 100) if avg_errors > 0 else 0,
                'severity': severity,
                'anomaly_type': 'spike',
                'detection_method': 'crawl_errors'
            }

            logger.warning(
                f"Crawl error spike detected: {site_domain} - errors "
                f"spiked to {current_value:.0f} (avg: {avg_errors:.0f})"
            )

            return anomaly

        return None

    def _calculate_severity(self, deviation_pct: float) -> str:
        """
        Calculate severity based on deviation percentage.

        Args:
            deviation_pct: Absolute deviation percentage

        Returns:
            Severity level: 'low', 'medium', 'high', or 'critical'
        """
        if deviation_pct >= 75:
            return 'critical'
        elif deviation_pct >= 50:
            return 'high'
        elif deviation_pct >= 30:
            return 'medium'
        else:
            return 'low'

    def _calculate_severity_from_zscore(self, abs_z_score: float) -> str:
        """
        Calculate severity based on z-score.

        Args:
            abs_z_score: Absolute z-score value

        Returns:
            Severity level
        """
        if abs_z_score >= 4.0:
            return 'critical'
        elif abs_z_score >= 3.0:
            return 'high'
        else:
            return 'medium'

    def _should_send_alert(self, site_id: int, metric_name: str, severity: str) -> bool:
        """
        Check if alert should be sent based on deduplication rules.

        Args:
            site_id: Site ID
            metric_name: Metric name
            severity: Severity level

        Returns:
            True if alert should be sent
        """
        # Always send critical alerts
        if severity == 'critical':
            return True

        # Check if alert was sent recently for this metric
        alert_sent_recently = self.db.check_alert_sent_recently(
            site_id, metric_name, hours=self.deduplication_hours
        )

        return not alert_sent_recently

    def store_anomalies(self, anomalies: List[Dict]) -> List[int]:
        """
        Store detected anomalies in the database.

        Args:
            anomalies: List of anomaly dictionaries

        Returns:
            List of anomaly IDs
        """
        anomaly_ids = []

        for anomaly in anomalies:
            try:
                anomaly_id = self.db.insert_anomaly(
                    site_id=anomaly['site_id'],
                    anomaly_date=anomaly['anomaly_date'],
                    metric_name=anomaly['metric_name'],
                    metric_value=anomaly['metric_value'],
                    expected_value=anomaly['expected_value'],
                    deviation_pct=anomaly['deviation_pct'],
                    severity=anomaly['severity'],
                    anomaly_type=anomaly['anomaly_type']
                )

                anomaly_ids.append(anomaly_id)
                anomaly['anomaly_id'] = anomaly_id

            except Exception as e:
                logger.error(f"Failed to store anomaly: {e}")

        return anomaly_ids


def run_anomaly_detection():
    """
    Run anomaly detection and return results.

    Returns:
        List of detected anomalies
    """
    detector = AnomalyDetector()
    anomalies = detector.detect_anomalies_for_all_sites()

    # Store anomalies in database
    if anomalies:
        detector.store_anomalies(anomalies)

    return anomalies
