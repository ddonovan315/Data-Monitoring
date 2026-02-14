"""
Daily aggregation of hourly metrics.

This module rolls up hourly Cloudflare data into daily totals and combines
data from all sources (Cloudflare, GSC, Bing) into daily aggregates.
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from core import get_database, get_config

logger = logging.getLogger(__name__)


class DailyAggregator:
    """Aggregate hourly metrics into daily summaries."""

    def __init__(self):
        """Initialize the aggregator."""
        self.config = get_config()
        self.db = get_database()

    def aggregate_yesterday(self) -> int:
        """
        Aggregate data for yesterday across all sites.

        Returns:
            Number of sites aggregated
        """
        yesterday = (datetime.now() - timedelta(days=1)).date()
        return self.aggregate_date(yesterday)

    def aggregate_date(self, target_date: datetime.date) -> int:
        """
        Aggregate data for a specific date across all sites.

        Args:
            target_date: Date to aggregate

        Returns:
            Number of sites aggregated
        """
        logger.info(f"Starting daily aggregation for {target_date}")

        sites = self.db.get_active_sites()
        sites_aggregated = 0

        for site in sites:
            try:
                self.aggregate_site_date(site['id'], site['domain'], target_date)
                sites_aggregated += 1

            except Exception as e:
                logger.error(f"Failed to aggregate {site['domain']} for {target_date}: {e}")

        logger.info(f"Aggregated {sites_aggregated}/{len(sites)} sites for {target_date}")

        return sites_aggregated

    def aggregate_site_date(self, site_id: int, site_domain: str, target_date: datetime.date):
        """
        Aggregate data for a specific site and date.

        Args:
            site_id: Site ID
            site_domain: Site domain
            target_date: Date to aggregate
        """
        logger.info(f"Aggregating {site_domain} for {target_date}")

        # Aggregate Cloudflare hourly data
        cf_metrics = self._aggregate_cloudflare(site_id, target_date)

        # Get GSC daily data
        gsc_metrics = self._get_gsc_metrics(site_id, target_date)

        # Get Bing daily data
        bing_metrics = self._get_bing_metrics(site_id, target_date)

        # Calculate data completeness
        completeness = self._calculate_completeness(cf_metrics, gsc_metrics, bing_metrics)

        # Store aggregated data
        self.db.store_daily_aggregate(
            site_id=site_id,
            aggregate_date=target_date,
            cf_total_requests=cf_metrics.get('total_requests', 0),
            cf_total_bandwidth_gb=cf_metrics.get('total_bandwidth_gb', 0.0),
            cf_unique_visitors=cf_metrics.get('unique_visitors', 0),
            gsc_impressions=gsc_metrics.get('impressions', 0),
            gsc_clicks=gsc_metrics.get('clicks', 0),
            bing_impressions=bing_metrics.get('impressions', 0),
            bing_clicks=bing_metrics.get('clicks', 0),
            bing_indexed_pages=bing_metrics.get('indexed_pages', 0),
            data_completeness=completeness
        )

        logger.info(
            f"  {site_domain}: CF={cf_metrics.get('hour_count', 0)}/24h, "
            f"GSC={'✓' if gsc_metrics else '✗'}, "
            f"Bing={'✓' if bing_metrics else '✗'}, "
            f"Completeness={completeness:.1f}%"
        )

    def _aggregate_cloudflare(self, site_id: int, target_date: datetime.date) -> Dict:
        """
        Aggregate Cloudflare hourly data to daily totals.

        Args:
            site_id: Site ID
            target_date: Date to aggregate

        Returns:
            Dictionary with aggregated metrics
        """
        # Calculate start and end timestamps for the target date
        start_datetime = datetime.combine(target_date, datetime.min.time())
        end_datetime = start_datetime + timedelta(days=1)

        query = """
            SELECT
                COUNT(*) as hour_count,
                SUM(requests) as total_requests,
                SUM(bandwidth_bytes) as total_bandwidth_bytes,
                MAX(unique_visitors) as unique_visitors,
                SUM(threats_blocked) as threats_blocked,
                SUM(pageviews) as pageviews
            FROM cloudflare_metrics
            WHERE site_id = %s
              AND metric_timestamp >= %s
              AND metric_timestamp < %s
        """

        result = self.db.execute_query(
            query,
            (site_id, start_datetime, end_datetime),
            fetch_one=True
        )

        if not result or result['hour_count'] == 0:
            logger.warning(f"No Cloudflare data for site {site_id} on {target_date}")
            return {
                'hour_count': 0,
                'total_requests': 0,
                'total_bandwidth_gb': 0.0,
                'unique_visitors': 0,
                'threats_blocked': 0,
                'pageviews': 0
            }

        # Convert bytes to GB
        total_bandwidth_gb = (result['total_bandwidth_bytes'] or 0) / (1024 ** 3)

        return {
            'hour_count': result['hour_count'],
            'total_requests': result['total_requests'] or 0,
            'total_bandwidth_gb': round(total_bandwidth_gb, 2),
            'unique_visitors': result['unique_visitors'] or 0,
            'threats_blocked': result['threats_blocked'] or 0,
            'pageviews': result['pageviews'] or 0
        }

    def _get_gsc_metrics(self, site_id: int, target_date: datetime.date) -> Optional[Dict]:
        """
        Get GSC metrics for a specific date.

        Args:
            site_id: Site ID
            target_date: Target date

        Returns:
            Dictionary with GSC metrics or None
        """
        query = """
            SELECT impressions, clicks, ctr, avg_position
            FROM gsc_metrics
            WHERE site_id = %s AND metric_date = %s
        """

        result = self.db.execute_query(query, (site_id, target_date), fetch_one=True)

        if result:
            return {
                'impressions': result['impressions'] or 0,
                'clicks': result['clicks'] or 0,
                'ctr': result['ctr'] or 0.0,
                'avg_position': result['avg_position'] or 0.0
            }

        return None

    def _get_bing_metrics(self, site_id: int, target_date: datetime.date) -> Optional[Dict]:
        """
        Get Bing metrics for a specific date.

        Args:
            site_id: Site ID
            target_date: Target date

        Returns:
            Dictionary with Bing metrics or None
        """
        query = """
            SELECT impressions, clicks, ctr, avg_position, indexed_pages, crawl_errors
            FROM bing_metrics
            WHERE site_id = %s AND metric_date = %s
        """

        result = self.db.execute_query(query, (site_id, target_date), fetch_one=True)

        if result:
            return {
                'impressions': result['impressions'] or 0,
                'clicks': result['clicks'] or 0,
                'ctr': result['ctr'] or 0.0,
                'avg_position': result['avg_position'] or 0.0,
                'indexed_pages': result['indexed_pages'] or 0,
                'crawl_errors': result['crawl_errors'] or 0
            }

        return None

    def _calculate_completeness(self, cf_metrics: Dict, gsc_metrics: Optional[Dict],
                                bing_metrics: Optional[Dict]) -> float:
        """
        Calculate data completeness percentage.

        Formula: (cf_hours/24 * 33%) + (gsc_present * 33%) + (bing_present * 33%)

        Args:
            cf_metrics: Cloudflare metrics
            gsc_metrics: GSC metrics (or None)
            bing_metrics: Bing metrics (or None)

        Returns:
            Completeness percentage (0-100)
        """
        cf_hours = cf_metrics.get('hour_count', 0)
        cf_completeness = (cf_hours / 24.0) * 33.33

        gsc_completeness = 33.33 if gsc_metrics else 0.0
        bing_completeness = 33.33 if bing_metrics else 0.0

        total_completeness = cf_completeness + gsc_completeness + bing_completeness

        return round(total_completeness, 2)

    def backfill_aggregates(self, days: int = 7) -> int:
        """
        Backfill daily aggregates for the last N days.

        Useful for initial setup or fixing gaps in data.

        Args:
            days: Number of days to backfill

        Returns:
            Total number of site-days aggregated
        """
        logger.info(f"Starting backfill for last {days} days")

        total_aggregated = 0

        for days_ago in range(days, 0, -1):
            target_date = (datetime.now() - timedelta(days=days_ago)).date()
            aggregated = self.aggregate_date(target_date)
            total_aggregated += aggregated

        logger.info(f"Backfill completed: {total_aggregated} site-days aggregated")

        return total_aggregated


def run_daily_aggregation(target_date: datetime.date = None) -> int:
    """
    Run daily aggregation.

    Args:
        target_date: Date to aggregate (defaults to yesterday)

    Returns:
        Number of sites aggregated
    """
    aggregator = DailyAggregator()

    if target_date:
        return aggregator.aggregate_date(target_date)
    else:
        return aggregator.aggregate_yesterday()


def run_backfill(days: int = 7) -> int:
    """
    Run backfill aggregation.

    Args:
        days: Number of days to backfill

    Returns:
        Total site-days aggregated
    """
    aggregator = DailyAggregator()
    return aggregator.backfill_aggregates(days)
