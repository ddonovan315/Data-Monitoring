"""
Bing Webmaster Tools collector using REST API.
"""

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List

import requests

from .base_collector import BaseCollector
from core.config_loader import get_config
from core.exceptions import (
    CollectorError,
    RateLimitError,
    AuthenticationError,
    TimeoutError,
    APIError
)

logger = logging.getLogger(__name__)


class BingCollector(BaseCollector):
    """Collector for Bing Webmaster Tools data."""

    def __init__(self, site_config: Dict[str, Any]):
        """
        Initialize Bing collector.

        Args:
            site_config: Site configuration dictionary
        """
        super().__init__(site_config)

        # Get Bing API credentials
        config_loader = get_config()
        api_config = config_loader.get_api_credentials('bing')

        self.api_key = api_config.get('api_key')
        self.api_endpoint = api_config.get('api_endpoint', 'https://ssl.bing.com/webmaster/api.svc/json')
        self.site_url = site_config.get('bing_site_url')

        if not self.api_key:
            raise AuthenticationError("Bing API key not configured", service="bing")

        if not self.site_url:
            raise CollectorError(f"Bing site URL not configured for {self.site_domain}")

        self.lookback_days = 7  # Bing typically provides last 7 days

    def collect_metrics(self) -> List[Dict[str, Any]]:
        """
        Collect daily search metrics and indexing stats from Bing.

        Returns:
            List of metric dictionaries with date and values

        Raises:
            CollectorError: If collection fails
        """
        self.log_collection_start()

        all_metrics = []

        # Fetch traffic stats (clicks, impressions, etc.)
        traffic_metrics = self._fetch_traffic_stats()

        # Fetch indexing stats (indexed pages)
        indexing_stats = self._fetch_indexing_stats()

        # Fetch crawl stats (errors)
        crawl_stats = self._fetch_crawl_stats()

        # Merge all data by date
        all_metrics = self._merge_metrics(traffic_metrics, indexing_stats, crawl_stats)

        self.log_collection_success(len(all_metrics))
        return all_metrics

    def _fetch_traffic_stats(self) -> Dict[str, Dict[str, Any]]:
        """
        Fetch traffic statistics from Bing.

        Returns:
            Dictionary mapping date to traffic metrics
        """
        url = f"{self.api_endpoint}/GetStats"

        params = {
            'siteUrl': self.site_url,
            'apikey': self.api_key
        }

        try:
            response = requests.get(url, params=params, timeout=self.timeout)

            self._check_response(response)

            data = response.json()

            # Parse response
            traffic_by_date = {}

            if 'd' in data and isinstance(data['d'], list):
                for item in data['d']:
                    date_str = item.get('Date')
                    if not date_str:
                        continue

                    # Parse date (format: /Date(1234567890000)/)
                    metric_date = self._parse_bing_date(date_str)
                    if not metric_date:
                        continue

                    traffic_by_date[metric_date] = {
                        'impressions': item.get('Impressions', 0),
                        'clicks': item.get('Clicks', 0),
                        'ctr': item.get('Clicks', 0) / item.get('Impressions', 1) if item.get('Impressions', 0) > 0 else 0.0,
                        'avg_position': item.get('AvgImpressionPosition', 0.0)
                    }

            return traffic_by_date

        except requests.exceptions.Timeout:
            raise TimeoutError(f"Bing API request timed out after {self.timeout}s")

        except requests.exceptions.RequestException as e:
            raise CollectorError(f"Bing API request failed: {e}")

    def _fetch_indexing_stats(self) -> Dict[str, Dict[str, Any]]:
        """
        Fetch indexing statistics from Bing.

        Returns:
            Dictionary mapping date to indexing metrics
        """
        url = f"{self.api_endpoint}/GetIndex"

        params = {
            'siteUrl': self.site_url,
            'apikey': self.api_key
        }

        try:
            response = requests.get(url, params=params, timeout=self.timeout)

            self._check_response(response)

            data = response.json()

            # Parse response - Bing returns current indexed pages count
            indexing_by_date = {}

            if 'd' in data and isinstance(data['d'], list):
                # Use today's date for current index count
                today = datetime.now().date()

                for item in data['d']:
                    indexed_pages = item.get('Indexed', 0)
                    indexing_by_date[today] = {
                        'indexed_pages': indexed_pages
                    }
                    break  # Only need the first (current) value

            return indexing_by_date

        except requests.exceptions.Timeout:
            raise TimeoutError(f"Bing API request timed out after {self.timeout}s")

        except requests.exceptions.RequestException as e:
            raise CollectorError(f"Bing API request failed: {e}")

    def _fetch_crawl_stats(self) -> Dict[str, Dict[str, Any]]:
        """
        Fetch crawl error statistics from Bing.

        Returns:
            Dictionary mapping date to crawl metrics
        """
        url = f"{self.api_endpoint}/GetCrawlStats"

        params = {
            'siteUrl': self.site_url,
            'apikey': self.api_key
        }

        try:
            response = requests.get(url, params=params, timeout=self.timeout)

            self._check_response(response)

            data = response.json()

            # Parse response
            crawl_by_date = {}

            if 'd' in data and isinstance(data['d'], list):
                for item in data['d']:
                    date_str = item.get('Date')
                    if not date_str:
                        continue

                    metric_date = self._parse_bing_date(date_str)
                    if not metric_date:
                        continue

                    crawl_by_date[metric_date] = {
                        'crawl_errors': item.get('CrawlErrors', 0)
                    }

            return crawl_by_date

        except requests.exceptions.Timeout:
            raise TimeoutError(f"Bing API request timed out after {self.timeout}s")

        except requests.exceptions.RequestException as e:
            # Crawl stats might not be available for all sites, don't fail
            self.logger.warning(f"Failed to fetch Bing crawl stats: {e}")
            return {}

    def _merge_metrics(self, traffic: Dict, indexing: Dict, crawl: Dict) -> List[Dict[str, Any]]:
        """
        Merge different metric types by date.

        Args:
            traffic: Traffic metrics by date
            indexing: Indexing metrics by date
            crawl: Crawl metrics by date

        Returns:
            List of merged metric dictionaries
        """
        all_dates = set(traffic.keys()) | set(indexing.keys()) | set(crawl.keys())

        metrics = []

        for metric_date in sorted(all_dates):
            metric = {
                'date': metric_date,
                'impressions': traffic.get(metric_date, {}).get('impressions', 0),
                'clicks': traffic.get(metric_date, {}).get('clicks', 0),
                'ctr': traffic.get(metric_date, {}).get('ctr', 0.0),
                'avg_position': traffic.get(metric_date, {}).get('avg_position', 0.0),
                'indexed_pages': indexing.get(metric_date, {}).get('indexed_pages', 0),
                'crawl_errors': crawl.get(metric_date, {}).get('crawl_errors', 0)
            }

            metrics.append(metric)

        return metrics

    def _check_response(self, response: requests.Response):
        """
        Check Bing API response for errors.

        Args:
            response: HTTP response

        Raises:
            Appropriate exception based on status code
        """
        if response.status_code == 429:
            retry_after = int(response.headers.get('Retry-After', 60))
            raise RateLimitError("Bing rate limit exceeded", retry_after=retry_after)

        if response.status_code == 401 or response.status_code == 403:
            raise AuthenticationError(
                f"Bing authentication failed: {response.text}",
                service="bing"
            )

        if response.status_code != 200:
            raise APIError(
                f"Bing API error: {response.text}",
                status_code=response.status_code,
                response=response.text
            )

    def _parse_bing_date(self, date_str: str) -> Any:
        """
        Parse Bing date format: /Date(1234567890000)/

        Args:
            date_str: Bing date string

        Returns:
            datetime.date object or None
        """
        try:
            # Extract timestamp from /Date(1234567890000)/
            if date_str.startswith('/Date(') and date_str.endswith(')/'):
                timestamp_ms = int(date_str[6:-2])
                timestamp_s = timestamp_ms / 1000
                dt = datetime.fromtimestamp(timestamp_s)
                return dt.date()
        except (ValueError, TypeError) as e:
            self.logger.warning(f"Failed to parse Bing date '{date_str}': {e}")

        return None

    def validate_credentials(self) -> bool:
        """
        Validate Bing API credentials by making a test request.

        Returns:
            True if credentials are valid

        Raises:
            AuthenticationError: If credentials are invalid
        """
        url = f"{self.api_endpoint}/GetStats"

        params = {
            'siteUrl': self.site_url,
            'apikey': self.api_key
        }

        try:
            response = requests.get(url, params=params, timeout=10)

            if response.status_code == 401 or response.status_code == 403:
                raise AuthenticationError(
                    "Bing authentication failed",
                    service="bing"
                )

            if response.status_code == 200:
                return True

            return False

        except requests.exceptions.RequestException as e:
            raise CollectorError(f"Failed to validate Bing credentials: {e}")

    def get_rate_limit_status(self) -> Dict[str, Any]:
        """
        Get current rate limit status.

        Returns:
            Dictionary with rate limit info
        """
        return {
            'limit': 300,  # Estimated limit
            'remaining': None,  # Not available
            'reset_time': None  # Not available
        }

    def _validate_metric(self, metric: Dict[str, Any]) -> bool:
        """
        Validate a single Bing metric entry.

        Args:
            metric: Metric dictionary

        Returns:
            True if valid
        """
        # Check required fields
        if 'date' not in metric:
            return False

        # Check that numeric fields are non-negative
        numeric_fields = ['impressions', 'clicks', 'indexed_pages', 'crawl_errors']

        for field in numeric_fields:
            if field in metric and metric[field] < 0:
                return False

        # Check CTR is between 0 and 1
        if 'ctr' in metric and (metric['ctr'] < 0 or metric['ctr'] > 1):
            return False

        return True
