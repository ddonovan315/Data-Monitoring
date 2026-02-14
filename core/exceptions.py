"""
Custom exceptions for the traffic monitoring system.
"""


class TrafficMonitorError(Exception):
    """Base exception for all traffic monitor errors."""
    pass


class CollectorError(TrafficMonitorError):
    """Base exception for collector-related errors."""
    pass


class RateLimitError(CollectorError):
    """Raised when API rate limit is exceeded."""

    def __init__(self, message="Rate limit exceeded", retry_after=None):
        self.retry_after = retry_after
        super().__init__(message)


class AuthenticationError(CollectorError):
    """Raised when API authentication fails."""

    def __init__(self, message="Authentication failed", service=None):
        self.service = service
        super().__init__(message)


class DataValidationError(TrafficMonitorError):
    """Raised when data validation fails."""

    def __init__(self, message="Data validation failed", field=None, value=None):
        self.field = field
        self.value = value
        super().__init__(message)


class PartialCollectionError(CollectorError):
    """Raised when collection partially succeeds but some collectors fail."""

    def __init__(self, message="Partial collection failure", failed_collectors=None):
        self.failed_collectors = failed_collectors or []
        super().__init__(message)


class DatabaseError(TrafficMonitorError):
    """Raised when database operations fail."""
    pass


class ConfigurationError(TrafficMonitorError):
    """Raised when configuration is invalid or missing."""
    pass


class TimeoutError(CollectorError):
    """Raised when API request times out."""
    pass


class APIError(CollectorError):
    """Raised for general API errors."""

    def __init__(self, message="API error occurred", status_code=None, response=None):
        self.status_code = status_code
        self.response = response
        super().__init__(message)
