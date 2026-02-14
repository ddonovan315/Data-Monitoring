"""
Base collector class with retry logic and error handling.
"""

import logging
import time
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from core.config_loader import get_config
from core.exceptions import (
    CollectorError,
    RateLimitError,
    AuthenticationError,
    TimeoutError,
    APIError
)

logger = logging.getLogger(__name__)


class BaseCollector(ABC):
    """Abstract base class for all data collectors."""

    def __init__(self, site_config: Dict[str, Any], collector_config: Dict[str, Any] = None):
        """
        Initialize collector.

        Args:
            site_config: Site configuration dictionary
            collector_config: Collector-specific configuration
        """
        self.site_config = site_config
        self.site_domain = site_config['domain']
        self.site_display_name = site_config.get('display_name', self.site_domain)

        # Load global collection config
        config_loader = get_config()
        self.collection_config = config_loader.get_collection_config()

        # Override with collector-specific config if provided
        if collector_config:
            self.collection_config.update(collector_config)

        self.retry_attempts = self.collection_config.get('retry_attempts', 3)
        self.retry_delay = self.collection_config.get('retry_delay_seconds', 5)
        self.backoff_multiplier = self.collection_config.get('retry_backoff_multiplier', 2)
        self.timeout = self.collection_config.get('timeout_seconds', 30)

        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

    @abstractmethod
    def collect_metrics(self) -> List[Dict[str, Any]]:
        """
        Collect metrics from the API.

        Returns:
            List of metric dictionaries

        Raises:
            CollectorError: If collection fails
        """
        pass

    @abstractmethod
    def validate_credentials(self) -> bool:
        """
        Validate API credentials.

        Returns:
            True if credentials are valid

        Raises:
            AuthenticationError: If credentials are invalid
        """
        pass

    @abstractmethod
    def get_rate_limit_status(self) -> Dict[str, Any]:
        """
        Get current rate limit status.

        Returns:
            Dictionary with rate limit info (limit, remaining, reset_time)
        """
        pass

    def _retry_with_backoff(self, func, *args, **kwargs) -> Any:
        """
        Execute function with exponential backoff retry logic.

        Args:
            func: Function to execute
            *args: Function positional arguments
            **kwargs: Function keyword arguments

        Returns:
            Function result

        Raises:
            CollectorError: If all retry attempts fail
            AuthenticationError: If auth fails (no retry)
        """
        last_exception = None

        for attempt in range(self.retry_attempts):
            try:
                return func(*args, **kwargs)

            except AuthenticationError as e:
                # Never retry auth errors - fail fast
                self.logger.error(f"Authentication failed for {self.site_domain}: {e}")
                raise

            except RateLimitError as e:
                # Handle rate limiting with exponential backoff
                retry_after = e.retry_after or (self.retry_delay * (self.backoff_multiplier ** attempt))
                self.logger.warning(
                    f"Rate limit exceeded for {self.site_domain}, "
                    f"retrying in {retry_after}s (attempt {attempt + 1}/{self.retry_attempts})"
                )
                if attempt < self.retry_attempts - 1:
                    time.sleep(retry_after)
                    continue
                else:
                    last_exception = e

            except TimeoutError as e:
                # Retry timeouts with increased delay
                retry_delay = self.retry_delay * (self.backoff_multiplier ** attempt)
                self.logger.warning(
                    f"Timeout for {self.site_domain}, "
                    f"retrying in {retry_delay}s (attempt {attempt + 1}/{self.retry_attempts})"
                )
                if attempt < self.retry_attempts - 1:
                    time.sleep(retry_delay)
                    continue
                else:
                    last_exception = e

            except APIError as e:
                # Retry 5xx errors, but not 4xx errors
                if e.status_code and 500 <= e.status_code < 600:
                    retry_delay = self.retry_delay * (self.backoff_multiplier ** attempt)
                    self.logger.warning(
                        f"Server error ({e.status_code}) for {self.site_domain}, "
                        f"retrying in {retry_delay}s (attempt {attempt + 1}/{self.retry_attempts})"
                    )
                    if attempt < self.retry_attempts - 1:
                        time.sleep(retry_delay)
                        continue
                    else:
                        last_exception = e
                else:
                    # 4xx errors - don't retry
                    self.logger.error(f"Client error ({e.status_code}) for {self.site_domain}: {e}")
                    raise

            except CollectorError as e:
                # Generic collector errors - retry with backoff
                retry_delay = self.retry_delay * (self.backoff_multiplier ** attempt)
                self.logger.warning(
                    f"Collection error for {self.site_domain}: {e}, "
                    f"retrying in {retry_delay}s (attempt {attempt + 1}/{self.retry_attempts})"
                )
                if attempt < self.retry_attempts - 1:
                    time.sleep(retry_delay)
                    continue
                else:
                    last_exception = e

            except Exception as e:
                # Unexpected errors - log and retry
                self.logger.exception(f"Unexpected error for {self.site_domain}: {e}")
                retry_delay = self.retry_delay * (self.backoff_multiplier ** attempt)
                if attempt < self.retry_attempts - 1:
                    time.sleep(retry_delay)
                    continue
                else:
                    last_exception = CollectorError(f"Unexpected error: {e}")

        # All retries exhausted
        if last_exception:
            raise last_exception
        else:
            raise CollectorError(f"All retry attempts exhausted for {self.site_domain}")

    def collect_with_retry(self) -> List[Dict[str, Any]]:
        """
        Collect metrics with automatic retry logic.

        Returns:
            List of metric dictionaries

        Raises:
            CollectorError: If collection fails after retries
        """
        return self._retry_with_backoff(self.collect_metrics)

    def validate_data(self, metrics: List[Dict[str, Any]]) -> bool:
        """
        Validate collected metrics data.

        Args:
            metrics: List of metric dictionaries

        Returns:
            True if data is valid

        Raises:
            DataValidationError: If data is invalid
        """
        from core.exceptions import DataValidationError

        if not metrics:
            self.logger.warning(f"No metrics collected for {self.site_domain}")
            return True  # Empty is valid, just means no data

        for i, metric in enumerate(metrics):
            # Check required fields based on collector type
            if not self._validate_metric(metric):
                raise DataValidationError(
                    f"Invalid metric data at index {i} for {self.site_domain}",
                    field="metric",
                    value=metric
                )

        return True

    def _validate_metric(self, metric: Dict[str, Any]) -> bool:
        """
        Validate a single metric entry.

        Args:
            metric: Metric dictionary

        Returns:
            True if valid
        """
        # Basic validation - subclasses should override for specific checks
        if not isinstance(metric, dict):
            return False

        # Check for timestamp or date field
        if 'timestamp' not in metric and 'date' not in metric:
            return False

        return True

    def get_collector_name(self) -> str:
        """
        Get the collector name.

        Returns:
            Collector name
        """
        return self.__class__.__name__.replace('Collector', '').lower()

    def get_last_collection_timestamp(self, db, site_id: int) -> Optional[str]:
        """
        Get the timestamp of the last successful collection.

        Args:
            db: Database instance
            site_id: Site ID

        Returns:
            ISO timestamp string or None
        """
        query = """
            SELECT MAX(completed_at) as last_run
            FROM collection_attempts
            WHERE site_id = %s
              AND collector_name = %s
              AND status = 'success'
        """
        result = db.execute_query(
            query,
            (site_id, self.get_collector_name()),
            fetch_one=True
        )

        if result and result['last_run']:
            return result['last_run'].isoformat()

        return None

    def log_collection_start(self):
        """Log the start of collection."""
        self.logger.info(f"Starting {self.get_collector_name()} collection for {self.site_domain}")

    def log_collection_success(self, data_points: int):
        """Log successful collection."""
        self.logger.info(
            f"Successfully collected {data_points} data points from "
            f"{self.get_collector_name()} for {self.site_domain}"
        )

    def log_collection_failure(self, error: Exception):
        """Log collection failure."""
        self.logger.error(
            f"Failed to collect from {self.get_collector_name()} "
            f"for {self.site_domain}: {error}"
        )
