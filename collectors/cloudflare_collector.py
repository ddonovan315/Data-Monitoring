"""
Cloudflare Analytics collector using GraphQL API.
"""

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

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


class CloudflareCollector(BaseCollector):
    """Collector for Cloudflare Analytics data via GraphQL API."""

    def __init__(self, site_config: Dict[str, Any]):
        """
        Initialize Cloudflare collector.

        Args:
            site_config: Site configuration dictionary
        """
        super().__init__(site_config)

        # Get Cloudflare API credentials
        config_loader = get_config()
        api_config = config_loader.get_api_credentials('cloudflare')

        self.api_token = api_config.get('api_token')
        self.api_endpoint = api_config.get('api_endpoint', 'https://api.cloudflare.com/client/v4/graphql')
        self.zone_id = site_config.get('cloudflare_zone_id')

        if not self.api_token:
            raise AuthenticationError("Cloudflare API token not configured", service="cloudflare")

        if not self.zone_id:
            raise CollectorError(f"Cloudflare zone ID not configured for {self.site_domain}")

        self.lookback_hours = self.collection_config.get('cloudflare_lookback_hours', 24)

    def collect_metrics(self) -> List[Dict[str, Any]]:
        """
        Collect hourly metrics from Cloudflare GraphQL API.

        Returns:
            List of metric dictionaries with timestamp and values

        Raises:
            CollectorError: If collection fails
        """
        self.log_collection_start()

        # Calculate time range
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(hours=self.lookback_hours)

        all_metrics = []

        # Fetch data in 6-hour chunks to avoid overwhelming the API
        chunk_hours = 6
        current_start = start_time

        while current_start < end_time:
            current_end = min(current_start + timedelta(hours=chunk_hours), end_time)

            chunk_metrics = self._fetch_metrics_chunk(current_start, current_end)
            all_metrics.extend(chunk_metrics)

            current_start = current_end

        self.log_collection_success(len(all_metrics))
        return all_metrics

    def _fetch_metrics_chunk(self, start_time: datetime, end_time: datetime) -> List[Dict[str, Any]]:
        """
        Fetch a chunk of metrics for a time range.

        Args:
            start_time: Start of time range
            end_time: End of time range

        Returns:
            List of metric dictionaries
        """
        # GraphQL query for httpRequests1hGroups
        query = """
        query ($zoneTag: string, $datetimeStart: Time!, $datetimeEnd: Time!) {
          viewer {
            zones(filter: { zoneTag: $zoneTag }) {
              httpRequests1hGroups(
                orderBy: [datetimeHour_ASC],
                limit: 10000,
                filter: {
                  datetime_geq: $datetimeStart,
                  datetime_lt: $datetimeEnd
                }
              ) {
                dimensions {
                  datetimeHour
                }
                sum {
                  requests
                  cachedRequests
                  bytes
                  threats
                  pageViews
                }
                uniq {
                  uniques
                }
                avg {
                  sampleInterval
                }
                ratio {
                  status2xx: requests(status: "2xx")
                  status3xx: requests(status: "3xx")
                  status4xx: requests(status: "4xx")
                  status5xx: requests(status: "5xx")
                }
              }
            }
          }
        }
        """

        variables = {
            "zoneTag": self.zone_id,
            "datetimeStart": start_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "datetimeEnd": end_time.strftime("%Y-%m-%dT%H:%M:%SZ")
        }

        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json"
        }

        try:
            response = requests.post(
                self.api_endpoint,
                json={"query": query, "variables": variables},
                headers=headers,
                timeout=self.timeout
            )

            # Check for rate limiting
            if response.status_code == 429:
                retry_after = int(response.headers.get('Retry-After', 60))
                raise RateLimitError("Cloudflare rate limit exceeded", retry_after=retry_after)

            # Check for authentication errors
            if response.status_code == 401 or response.status_code == 403:
                raise AuthenticationError(
                    f"Cloudflare authentication failed: {response.text}",
                    service="cloudflare"
                )

            # Check for other errors
            if response.status_code != 200:
                raise APIError(
                    f"Cloudflare API error: {response.text}",
                    status_code=response.status_code,
                    response=response.text
                )

            data = response.json()

            # Check for GraphQL errors
            if 'errors' in data:
                error_messages = [err.get('message', str(err)) for err in data['errors']]
                raise CollectorError(f"Cloudflare GraphQL errors: {', '.join(error_messages)}")

            # Extract metrics from response
            metrics = self._parse_response(data)
            return metrics

        except requests.exceptions.Timeout:
            raise TimeoutError(f"Cloudflare API request timed out after {self.timeout}s")

        except requests.exceptions.RequestException as e:
            raise CollectorError(f"Cloudflare API request failed: {e}")

    def _parse_response(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Parse Cloudflare GraphQL response into metrics list.

        Args:
            data: GraphQL response data

        Returns:
            List of metric dictionaries
        """
        metrics = []

        try:
            zones = data.get('data', {}).get('viewer', {}).get('zones', [])

            if not zones:
                self.logger.warning(f"No zone data returned for {self.site_domain}")
                return metrics

            groups = zones[0].get('httpRequests1hGroups', [])

            for group in groups:
                dimensions = group.get('dimensions', {})
                sums = group.get('sum', {})
                uniq = group.get('uniq', {})
                ratio = group.get('ratio', {})

                # Parse timestamp
                timestamp_str = dimensions.get('datetimeHour')
                if not timestamp_str:
                    continue

                # Convert to datetime
                timestamp = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))

                # Build metric dictionary
                metric = {
                    'timestamp': timestamp,
                    'requests': sums.get('requests', 0),
                    'cached_requests': sums.get('cachedRequests', 0),
                    'bandwidth_bytes': sums.get('bytes', 0),
                    'unique_visitors': uniq.get('uniques', 0),
                    'threats_blocked': sums.get('threats', 0),
                    'pageviews': sums.get('pageViews', 0),
                    'status_2xx': int(ratio.get('status2xx', 0) * sums.get('requests', 0)),
                    'status_3xx': int(ratio.get('status3xx', 0) * sums.get('requests', 0)),
                    'status_4xx': int(ratio.get('status4xx', 0) * sums.get('requests', 0)),
                    'status_5xx': int(ratio.get('status5xx', 0) * sums.get('requests', 0))
                }

                metrics.append(metric)

        except (KeyError, TypeError, ValueError) as e:
            raise CollectorError(f"Failed to parse Cloudflare response: {e}")

        return metrics

    def validate_credentials(self) -> bool:
        """
        Validate Cloudflare API credentials by making a test request.

        Returns:
            True if credentials are valid

        Raises:
            AuthenticationError: If credentials are invalid
        """
        # Simple query to check authentication
        query = """
        query ($zoneTag: string) {
          viewer {
            zones(filter: { zoneTag: $zoneTag }) {
              zoneTag
            }
          }
        }
        """

        variables = {"zoneTag": self.zone_id}

        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json"
        }

        try:
            response = requests.post(
                self.api_endpoint,
                json={"query": query, "variables": variables},
                headers=headers,
                timeout=10
            )

            if response.status_code == 401 or response.status_code == 403:
                raise AuthenticationError(
                    "Cloudflare authentication failed",
                    service="cloudflare"
                )

            if response.status_code == 200:
                data = response.json()
                if 'errors' in data:
                    raise AuthenticationError(
                        f"Cloudflare authentication error: {data['errors']}",
                        service="cloudflare"
                    )
                return True

            return False

        except requests.exceptions.RequestException as e:
            raise CollectorError(f"Failed to validate Cloudflare credentials: {e}")

    def get_rate_limit_status(self) -> Dict[str, Any]:
        """
        Get current rate limit status.

        Note: Cloudflare doesn't provide rate limit info in headers for GraphQL,
        so this is a placeholder.

        Returns:
            Dictionary with rate limit info
        """
        return {
            'limit': 1200,  # 1200 requests per minute
            'remaining': None,  # Not available
            'reset_time': None  # Not available
        }

    def _validate_metric(self, metric: Dict[str, Any]) -> bool:
        """
        Validate a single Cloudflare metric entry.

        Args:
            metric: Metric dictionary

        Returns:
            True if valid
        """
        # Check required fields
        if 'timestamp' not in metric:
            return False

        # Check that numeric fields are non-negative
        numeric_fields = [
            'requests', 'cached_requests', 'bandwidth_bytes',
            'unique_visitors', 'threats_blocked', 'pageviews'
        ]

        for field in numeric_fields:
            if field in metric and metric[field] < 0:
                self.logger.warning(f"Negative value for {field}: {metric[field]}")
                return False

        # Check timestamp is recent (within 48 hours)
        if isinstance(metric['timestamp'], datetime):
            age = datetime.utcnow() - metric['timestamp'].replace(tzinfo=None)
            if age > timedelta(hours=48):
                self.logger.warning(f"Timestamp too old: {metric['timestamp']}")
                # Don't reject, just warn
                pass

        return True
