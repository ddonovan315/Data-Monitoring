#!/usr/bin/env python3
"""
Main orchestrator for hourly traffic data collection.

This script is designed to be run hourly via cron. It:
1. Fetches metrics from all active sites
2. Stores data in the database
3. Handles partial failures gracefully
4. Logs collection attempts
5. Sends alerts if critical failures occur
"""

import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from core import get_config, get_database
from core.exceptions import CollectorError, AuthenticationError, PartialCollectionError
from collectors import CloudflareCollector, GSCCollector, BingCollector


# Configure logging
def setup_logging():
    """Set up logging configuration."""
    config = get_config()
    log_config = config.get_logging_config()

    log_file = Path(__file__).parent / log_config.get('file', 'logs/traffic_monitor.log')
    log_file.parent.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        level=getattr(logging, log_config.get('level', 'INFO')),
        format=log_config.get('format', '%(asctime)s - %(name)s - %(levelname)s - %(message)s'),
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler()
        ]
    )


logger = logging.getLogger(__name__)


class CollectionOrchestrator:
    """Orchestrates data collection from all sources."""

    def __init__(self):
        """Initialize the orchestrator."""
        self.config = get_config()
        self.db = get_database()
        self.run_id = None

    def run_hourly_collection(self) -> bool:
        """
        Run hourly collection for all active sites.

        Returns:
            True if collection succeeded (all or partial), False if total failure

        Raises:
            Exception: Only for critical errors that should stop execution
        """
        logger.info("=" * 80)
        logger.info("Starting hourly collection run")
        logger.info("=" * 80)

        # Start collection run tracking
        self.run_id = self.db.start_collection_run()
        logger.info(f"Collection run ID: {self.run_id}")

        # Get all active sites
        sites = self.db.get_active_sites()
        logger.info(f"Found {len(sites)} active sites")

        if not sites:
            logger.warning("No active sites found, aborting collection")
            self.db.complete_collection_run(
                self.run_id, 'failed', 0, 0,
                {'cloudflare': 0, 'gsc': 0, 'bing': 0}
            )
            return False

        # Track overall statistics
        sites_attempted = len(sites)
        sites_succeeded = 0
        collector_stats = {
            'cloudflare': {'success': 0, 'failed': 0, 'data_points': 0},
            'gsc': {'success': 0, 'failed': 0, 'data_points': 0},
            'bing': {'success': 0, 'failed': 0, 'data_points': 0}
        }

        # Collect from each site
        for site in sites:
            site_success = self._collect_site_data(site, collector_stats)
            if site_success:
                sites_succeeded += 1

        # Determine final status
        if sites_succeeded == 0:
            status = 'failed'
        elif sites_succeeded < sites_attempted:
            status = 'partial'
        else:
            status = 'completed'

        # Complete collection run
        collectors_run = {
            name: {
                'success_count': stats['success'],
                'failed_count': stats['failed'],
                'total_data_points': stats['data_points']
            }
            for name, stats in collector_stats.items()
        }

        self.db.complete_collection_run(
            self.run_id, status, sites_attempted, sites_succeeded, collectors_run
        )

        # Log summary
        logger.info("=" * 80)
        logger.info(f"Collection run completed: {status.upper()}")
        logger.info(f"Sites: {sites_succeeded}/{sites_attempted} succeeded")
        logger.info(f"Cloudflare: {collector_stats['cloudflare']['success']} succeeded, "
                   f"{collector_stats['cloudflare']['failed']} failed, "
                   f"{collector_stats['cloudflare']['data_points']} data points")
        logger.info(f"GSC: {collector_stats['gsc']['success']} succeeded, "
                   f"{collector_stats['gsc']['failed']} failed, "
                   f"{collector_stats['gsc']['data_points']} data points")
        logger.info(f"Bing: {collector_stats['bing']['success']} succeeded, "
                   f"{collector_stats['bing']['failed']} failed, "
                   f"{collector_stats['bing']['data_points']} data points")
        logger.info("=" * 80)

        # If total failure, send critical alert
        if status == 'failed':
            self._send_critical_failure_alert(sites)
            return False

        return True

    def _collect_site_data(self, site: Dict, collector_stats: Dict) -> bool:
        """
        Collect data for a single site from all collectors.

        Args:
            site: Site configuration dictionary
            collector_stats: Dictionary to track collector statistics

        Returns:
            True if at least one collector succeeded
        """
        site_id = site['id']
        site_domain = site['domain']
        site_name = site['display_name']

        logger.info(f"\nCollecting data for: {site_name} ({site_domain})")

        site_success_count = 0

        # Collect from Cloudflare
        cf_result = self._run_collector(
            'cloudflare',
            lambda: CloudflareCollector(site),
            site_id,
            collector_stats['cloudflare']
        )
        if cf_result:
            site_success_count += 1

        # Collect from Google Search Console
        gsc_result = self._run_collector(
            'gsc',
            lambda: GSCCollector(site),
            site_id,
            collector_stats['gsc']
        )
        if gsc_result:
            site_success_count += 1

        # Collect from Bing
        bing_result = self._run_collector(
            'bing',
            lambda: BingCollector(site),
            site_id,
            collector_stats['bing']
        )
        if bing_result:
            site_success_count += 1

        # Site succeeded if at least one collector worked
        success = site_success_count > 0

        if success:
            logger.info(f"✓ Site {site_domain}: {site_success_count}/3 collectors succeeded")
        else:
            logger.error(f"✗ Site {site_domain}: All collectors failed")

        return success

    def _run_collector(self, collector_name: str, collector_factory, site_id: int,
                       stats: Dict) -> bool:
        """
        Run a single collector and store results.

        Args:
            collector_name: Name of the collector
            collector_factory: Function that creates the collector instance
            site_id: Site ID
            stats: Statistics dictionary to update

        Returns:
            True if collection succeeded
        """
        retry_count = 0
        data_points = 0
        error_code = None
        error_message = None
        status = 'failed'

        try:
            # Create collector instance
            collector = collector_factory()

            # Collect metrics with retry
            metrics = collector.collect_with_retry()

            # Validate data
            collector.validate_data(metrics)

            # Store in database
            data_points = len(metrics)

            if collector_name == 'cloudflare':
                self.db.store_cloudflare_metrics(site_id, metrics)
            elif collector_name == 'gsc':
                self.db.store_gsc_metrics(site_id, metrics)
            elif collector_name == 'bing':
                self.db.store_bing_metrics(site_id, metrics)

            status = 'success'
            stats['success'] += 1
            stats['data_points'] += data_points

            logger.info(f"  ✓ {collector_name}: {data_points} data points collected")

        except AuthenticationError as e:
            error_code = 'AUTH_ERROR'
            error_message = str(e)
            stats['failed'] += 1
            logger.error(f"  ✗ {collector_name}: Authentication failed - {e}")

        except CollectorError as e:
            error_code = 'COLLECTOR_ERROR'
            error_message = str(e)
            stats['failed'] += 1
            logger.error(f"  ✗ {collector_name}: Collection failed - {e}")

        except Exception as e:
            error_code = 'UNEXPECTED_ERROR'
            error_message = str(e)
            stats['failed'] += 1
            logger.exception(f"  ✗ {collector_name}: Unexpected error - {e}")

        finally:
            # Record collection attempt in database
            self.db.record_collection_attempt(
                run_id=self.run_id,
                site_id=site_id,
                collector_name=collector_name,
                status=status,
                data_points_collected=data_points,
                error_code=error_code,
                error_message=error_message,
                retry_count=retry_count
            )

        return status == 'success'

    def _send_critical_failure_alert(self, sites: List[Dict]):
        """
        Send alert for critical total failure.

        Args:
            sites: List of sites that failed
        """
        try:
            from reporting.email_notifier import EmailNotifier

            notifier = EmailNotifier()

            subject = "CRITICAL: Traffic Monitor Total Failure"
            message = f"""
            <h2>Critical Alert: Complete Collection Failure</h2>

            <p>All data collection attempts failed for the hourly run at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}.</p>

            <p><strong>Affected sites:</strong></p>
            <ul>
            {''.join([f"<li>{site['display_name']} ({site['domain']})</li>" for site in sites])}
            </ul>

            <p>Please investigate the issue immediately.</p>

            <p>Run ID: {self.run_id}</p>
            """

            notifier.send_alert(
                subject=subject,
                body=message,
                severity='critical'
            )

            logger.info("Critical failure alert sent")

        except Exception as e:
            logger.error(f"Failed to send critical failure alert: {e}")


def main():
    """Main entry point for hourly collection."""
    try:
        setup_logging()

        orchestrator = CollectionOrchestrator()
        success = orchestrator.run_hourly_collection()

        if success:
            logger.info("Collection completed successfully")
            sys.exit(0)
        else:
            logger.error("Collection failed")
            sys.exit(1)

    except KeyboardInterrupt:
        logger.info("Collection interrupted by user")
        sys.exit(130)

    except Exception as e:
        logger.exception(f"Fatal error in collection: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
