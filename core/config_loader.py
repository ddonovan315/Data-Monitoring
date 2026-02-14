"""
Configuration loader with environment variable interpolation.
"""

import json
import os
import re
from pathlib import Path
from typing import Any, Dict

from .exceptions import ConfigurationError


class ConfigLoader:
    """Load and manage configuration with environment variable support."""

    def __init__(self, config_path: str = None):
        """
        Initialize the configuration loader.

        Args:
            config_path: Path to config.json file. If None, uses default location.
        """
        if config_path is None:
            # Default to config/config.json relative to project root
            project_root = Path(__file__).parent.parent
            config_path = project_root / "config" / "config.json"

        self.config_path = Path(config_path)
        self._config = None
        self._load_config()

    def _load_config(self):
        """Load configuration from JSON file."""
        if not self.config_path.exists():
            raise ConfigurationError(f"Configuration file not found: {self.config_path}")

        try:
            with open(self.config_path, 'r') as f:
                raw_config = json.load(f)

            # Recursively interpolate environment variables
            self._config = self._interpolate_env_vars(raw_config)

        except json.JSONDecodeError as e:
            raise ConfigurationError(f"Invalid JSON in configuration file: {e}")
        except Exception as e:
            raise ConfigurationError(f"Error loading configuration: {e}")

    def _interpolate_env_vars(self, obj: Any) -> Any:
        """
        Recursively interpolate environment variables in configuration.

        Supports ${VAR_NAME} syntax. Variables can have default values: ${VAR_NAME:default}

        Args:
            obj: Configuration object (dict, list, str, or other)

        Returns:
            Configuration with interpolated values
        """
        if isinstance(obj, dict):
            return {key: self._interpolate_env_vars(value) for key, value in obj.items()}
        elif isinstance(obj, list):
            return [self._interpolate_env_vars(item) for item in obj]
        elif isinstance(obj, str):
            return self._interpolate_string(obj)
        else:
            return obj

    def _interpolate_string(self, value: str) -> str:
        """
        Interpolate environment variables in a string.

        Supports:
        - ${VAR_NAME} - Replace with environment variable
        - ${VAR_NAME:default} - Use default if variable not set

        Args:
            value: String potentially containing ${VAR_NAME} patterns

        Returns:
            String with interpolated values
        """
        # Pattern to match ${VAR_NAME} or ${VAR_NAME:default}
        pattern = r'\$\{([^}:]+)(?::([^}]*))?\}'

        def replace_var(match):
            var_name = match.group(1)
            default_value = match.group(2) if match.group(2) is not None else None

            env_value = os.environ.get(var_name)

            if env_value is not None:
                return env_value
            elif default_value is not None:
                return default_value
            else:
                # Variable not found and no default - leave as is or raise error
                # For now, we'll leave it as is to make it obvious something is missing
                return match.group(0)

        return re.sub(pattern, replace_var, value)

    def get(self, key_path: str, default: Any = None) -> Any:
        """
        Get configuration value using dot notation.

        Args:
            key_path: Dot-separated path (e.g., 'database.host')
            default: Default value if key not found

        Returns:
            Configuration value or default
        """
        keys = key_path.split('.')
        value = self._config

        for key in keys:
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return default

        return value

    def get_database_config(self) -> Dict[str, Any]:
        """Get database configuration."""
        return self.get('database', {})

    def get_sites(self) -> list:
        """Get list of all configured sites."""
        return self.get('sites', [])

    def get_active_sites(self) -> list:
        """Get list of active sites only."""
        sites = self.get_sites()
        return [site for site in sites if site.get('active', True)]

    def get_collection_config(self) -> Dict[str, Any]:
        """Get collection configuration."""
        return self.get('collection', {})

    def get_anomaly_detection_config(self) -> Dict[str, Any]:
        """Get anomaly detection configuration."""
        return self.get('anomaly_detection', {})

    def get_alerting_config(self) -> Dict[str, Any]:
        """Get alerting configuration."""
        return self.get('alerting', {})

    def get_logging_config(self) -> Dict[str, Any]:
        """Get logging configuration."""
        return self.get('logging', {})

    def get_api_credentials(self, service: str) -> Dict[str, Any]:
        """
        Get API credentials for a specific service.

        Args:
            service: Service name ('cloudflare', 'gsc', 'bing')

        Returns:
            API credentials dictionary
        """
        return self.get(f'api_credentials.{service}', {})

    def reload(self):
        """Reload configuration from file."""
        self._load_config()

    @property
    def config(self) -> Dict[str, Any]:
        """Get the full configuration dictionary."""
        return self._config


# Singleton instance
_config_loader = None


def get_config(config_path: str = None) -> ConfigLoader:
    """
    Get or create the singleton configuration loader instance.

    Args:
        config_path: Path to config file (only used on first call)

    Returns:
        ConfigLoader instance
    """
    global _config_loader
    if _config_loader is None:
        _config_loader = ConfigLoader(config_path)
    return _config_loader


def reload_config():
    """Reload the configuration from file."""
    global _config_loader
    if _config_loader is not None:
        _config_loader.reload()
