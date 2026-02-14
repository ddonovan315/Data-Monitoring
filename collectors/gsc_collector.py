"""
Google Search Console collector using REST API with OAuth2 service account.
"""

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .base_collector import BaseCollector
from core.config_loader import get_config
from core.exceptions import (
    CollectorError,
    RateLimitError,
    AuthenticationError,
    APIError
)

logger = logging.getLogger(__name__)


class GSCCollector(BaseCollector):
    """Collector for Google Search Console data."""

    # Google Search Console API scopes
    SCOPES = ['https://www.googleapis.com/auth/webmasters.readonly']

    def __init__(self, site_config: Dict[str, Any]):
        """
        Initialize GSC collector.

        Args:
            site_config: Site configuration dictionary
        """
        super().__init__(site_config)

        # Get GSC API credentials
        config_loader = get_config()
        api_config = config_loader.get_api_credentials('gsc')

        self.service_account_file = api_config.get('service_account_json')
        self.property_url = site_config.get('gsc_property_url')

        if not self.service_account_file:
            raise AuthenticationError("GSC service account file not configured", service="gsc")

        if not self.property_url:
            raise CollectorError(f"GSC property URL not configured for {self.site_domain}")

        self.lookback_days = self.collection_config.get('gsc_lookback_days', 3)
        self._service = None

    def _get_service(self):
        """
        Get or create the GSC API service.

        Returns:
            Google Search Console API service

        Raises:
            AuthenticationError: If authentication fails
        """
        if self._service is None:
            try:
                credentials = service_account.Credentials.from_service_account_file(
                    self.service_account_file,
                    scopes=self.SCOPES
                )
                self._service = build('searchconsole', 'v1', credentials=credentials)

            except FileNotFoundError:
                raise AuthenticationError(
                    f"GSC service account file not found: {self.service_account_file}",
                    service="gsc"
                )
            except Exception as e:
                raise AuthenticationError(
                    f"Failed to authenticate with GSC: {e}",
                    service="gsc"
                )

        return self._service

    def collect_metrics(self) -> List[Dict[str, Any]]:
        """
        Collect daily search metrics from Google Search Console.

        Note: GSC has 2-3 day data latency, so we fetch data from 3+ days ago.

        Returns:
            List of metric dictionaries with date and values

        Raises:
            CollectorError: If collection fails
        """
        self.log_collection_start()

        service = self._get_service()

        # GSC has 2-3 day latency, so we look back starting from 3 days ago
        end_date = (datetime.now() - timedelta(days=3)).date()
        start_date = end_date - timedelta(days=self.lookback_days)

        all_metrics = []

        try:
            # Build the request
            request_body = {
                'startDate': start_date.strftime('%Y-%m-%d'),
                'endDate': end_date.strftime('%Y-%m-%d'),
                'dimensions': ['date'],
                'rowLimit': 25000,  # Maximum allowed
                'startRow': 0
            }

            # Fetch data with pagination
            while True:
                try:
                    response = service.searchanalytics().query(
                        siteUrl=self.property_url,
                        body=request_body
                    ).execute()

                    rows = response.get('rows', [])
                    if not rows:
                        break

                    # Parse rows into metrics
                    for row in rows:
                        date_str = row['keys'][0]  # Date is the first dimension
                        metric_date = datetime.strptime(date_str, '%Y-%m-%d').date()

                        metric = {
                            'date': metric_date,
                            'impressions': row.get('impressions', 0),
                            'clicks': row.get('clicks', 0),
                            'ctr': row.get('ctr', 0.0),
                            'avg_position': row.get('position', 0.0)
                        }

                        all_metrics.append(metric)

                    # Check if there are more rows
                    if len(rows) < request_body['rowLimit']:
                        break

                    # Move to next page
                    request_body['startRow'] += len(rows)

                except HttpError as e:
                    self._handle_http_error(e)

        except HttpError as e:
            self._handle_http_error(e)

        except Exception as e:
            raise CollectorError(f"GSC collection failed: {e}")

        self.log_collection_success(len(all_metrics))
        return all_metrics

    def _handle_http_error(self, error: HttpError):
        """
        Handle Google API HTTP errors.

        Args:
            error: HttpError from Google API

        Raises:
            Appropriate CollectorError subclass
        """
        if error.resp.status == 401 or error.resp.status == 403:
            raise AuthenticationError(
                f"GSC authentication failed: {error}",
                service="gsc"
            )
        elif error.resp.status == 429:
            raise RateLimitError("GSC rate limit exceeded", retry_after=60)
        elif error.resp.status >= 500:
            raise APIError(
                f"GSC server error: {error}",
                status_code=error.resp.status
            )
        else:
            raise CollectorError(f"GSC API error: {error}")

    def validate_credentials(self) -> bool:
        """
        Validate GSC API credentials by making a test request.

        Returns:
            True if credentials are valid

        Raises:
            AuthenticationError: If credentials are invalid
        """
        try:
            service = self._get_service()

            # Try to list sites to validate credentials
            response = service.sites().list().execute()

            # Check if our property is in the list
            sites = response.get('siteEntry', [])
            property_urls = [site['siteUrl'] for site in sites]

            if self.property_url not in property_urls:
                self.logger.warning(
                    f"Property {self.property_url} not found in GSC account. "
                    f"Available properties: {property_urls}"
                )

            return True

        except HttpError as e:
            if e.resp.status == 401 or e.resp.status == 403:
                raise AuthenticationError(
                    "GSC authentication failed",
                    service="gsc"
                )
            raise CollectorError(f"Failed to validate GSC credentials: {e}")

        except Exception as e:
            raise CollectorError(f"Failed to validate GSC credentials: {e}")

    def get_rate_limit_status(self) -> Dict[str, Any]:
        """
        Get current rate limit status.

        Returns:
            Dictionary with rate limit info
        """
        return {
            'limit': 600,  # 600 queries per minute
            'remaining': None,  # Not available without tracking
            'reset_time': None  # Not available
        }

    def _validate_metric(self, metric: Dict[str, Any]) -> bool:
        """
        Validate a single GSC metric entry.

        Args:
            metric: Metric dictionary

        Returns:
            True if valid
        """
        # Check required fields
        if 'date' not in metric:
            return False

        # Check that numeric fields are non-negative
        if 'impressions' in metric and metric['impressions'] < 0:
            return False
        if 'clicks' in metric and metric['clicks'] < 0:
            return False

        # Check CTR is between 0 and 1
        if 'ctr' in metric and (metric['ctr'] < 0 or metric['ctr'] > 1):
            return False

        # Check position is positive
        if 'avg_position' in metric and metric['avg_position'] < 0:
            return False

        return True
