#!/usr/bin/env python3
"""
Command-line interface for the Traffic Monitoring System.
"""

import argparse
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from core import get_config, get_database
from orchestrator import CollectionOrchestrator
from analysis import run_anomaly_detection, run_daily_aggregation, run_backfill
from reporting import CLIReporter, EmailNotifier, send_test_alert
from collectors import CloudflareCollector, GSCCollector, BingCollector

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def cmd_collect(args):
    """Run data collection."""
    orchestrator = CollectionOrchestrator()

    if args.site:
        # Collect for specific site
        logger.info(f"Collecting data for site: {args.site}")
        # Not implemented - would need to modify orchestrator
        print("Single site collection not yet implemented. Use orchestrator.py for full collection.")
        return 1
    else:
        # Collect for all sites
        success = orchestrator.run_hourly_collection()
        return 0 if success else 1


def cmd_report(args):
    """Generate reports."""
    reporter = CLIReporter()

    if args.report_type == 'daily':
        # Parse date if provided
        date = None
        if args.date:
            date = datetime.strptime(args.date, '%Y-%m-%d').date()

        reporter.show_daily_summary(
            site_domain=args.site if args.site != 'all' else None,
            date=date
        )

    elif args.report_type == 'weekly':
        # Show trends for the last 7 days
        if args.site and args.site != 'all':
            reporter.show_trends(args.site, days=7)
        else:
            # Show all sites
            db = get_database()
            sites = db.get_active_sites()
            for site in sites:
                reporter.show_trends(site['domain'], days=7)
                print()

    return 0


def cmd_anomalies(args):
    """Manage anomalies."""
    if args.action == 'list':
        reporter = CLIReporter()
        reporter.show_anomalies(
            hours=args.hours,
            min_severity=args.severity,
            site_domain=args.site if args.site != 'all' else None
        )

    elif args.action == 'acknowledge':
        # Mark anomaly as acknowledged
        if not args.id:
            print("Error: --id required for acknowledge action")
            return 1

        db = get_database()
        query = "UPDATE anomalies SET status = 'acknowledged' WHERE id = %s"
        db.execute_update(query, (args.id,))
        print(f"Anomaly {args.id} marked as acknowledged")

    elif args.action == 'detect':
        # Run anomaly detection
        print("Running anomaly detection...")
        anomalies = run_anomaly_detection()
        print(f"Detected {len(anomalies)} anomalies")

        # Send email alerts if requested
        if args.send_alerts:
            notifier = EmailNotifier()
            alerts_sent = notifier.send_anomaly_alerts(anomalies)
            print(f"Sent {alerts_sent} alert emails")

    return 0


def cmd_health(args):
    """Show system health."""
    reporter = CLIReporter()
    reporter.show_health_status()

    if args.collectors:
        # Test each collector
        print("\n[Testing Collectors]")

        config = get_config()
        db = get_database()
        sites = db.get_active_sites()

        if not sites:
            print("No active sites found")
            return 1

        # Test with first site
        site = sites[0]
        print(f"\nTesting collectors for: {site['domain']}")

        # Test Cloudflare
        try:
            print("  Cloudflare: ", end="")
            cf = CloudflareCollector(site)
            cf.validate_credentials()
            print("✓ OK")
        except Exception as e:
            print(f"✗ FAILED - {e}")

        # Test GSC
        try:
            print("  GSC:        ", end="")
            gsc = GSCCollector(site)
            gsc.validate_credentials()
            print("✓ OK")
        except Exception as e:
            print(f"✗ FAILED - {e}")

        # Test Bing
        try:
            print("  Bing:       ", end="")
            bing = BingCollector(site)
            bing.validate_credentials()
            print("✓ OK")
        except Exception as e:
            print(f"✗ FAILED - {e}")

    return 0


def cmd_validate_credentials(args):
    """Validate API credentials."""
    print("Validating API credentials...\n")

    config = get_config()
    db = get_database()
    sites = db.get_active_sites()

    if not sites:
        print("No active sites found")
        return 1

    all_valid = True

    for site in sites:
        print(f"Site: {site['display_name']} ({site['domain']})")

        # Cloudflare
        try:
            cf = CloudflareCollector(site)
            cf.validate_credentials()
            print("  ✓ Cloudflare credentials valid")
        except Exception as e:
            print(f"  ✗ Cloudflare credentials invalid: {e}")
            all_valid = False

        # GSC
        try:
            gsc = GSCCollector(site)
            gsc.validate_credentials()
            print("  ✓ GSC credentials valid")
        except Exception as e:
            print(f"  ✗ GSC credentials invalid: {e}")
            all_valid = False

        # Bing
        try:
            bing = BingCollector(site)
            bing.validate_credentials()
            print("  ✓ Bing credentials valid")
        except Exception as e:
            print(f"  ✗ Bing credentials invalid: {e}")
            all_valid = False

        print()

    if all_valid:
        print("All credentials validated successfully ✓")
        return 0
    else:
        print("Some credentials failed validation ✗")
        return 1


def cmd_aggregate(args):
    """Run daily aggregation."""
    if args.backfill:
        print(f"Running backfill for last {args.days} days...")
        total = run_backfill(days=args.days)
        print(f"Backfill completed: {total} site-days aggregated")
    else:
        # Aggregate specific date or yesterday
        if args.date:
            target_date = datetime.strptime(args.date, '%Y-%m-%d').date()
        else:
            target_date = None

        print(f"Running daily aggregation for {target_date or 'yesterday'}...")
        count = run_daily_aggregation(target_date)
        print(f"Aggregated {count} sites")

    return 0


def cmd_test_alert(args):
    """Send a test alert email."""
    try:
        send_test_alert()
        return 0
    except Exception as e:
        print(f"Failed to send test alert: {e}")
        return 1


def main():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description='Traffic Monitoring System CLI',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    subparsers = parser.add_subparsers(dest='command', help='Available commands')

    # collect command
    collect_parser = subparsers.add_parser('collect', help='Run data collection')
    collect_parser.add_argument('--site', help='Specific site to collect (default: all)')
    collect_parser.set_defaults(func=cmd_collect)

    # report command
    report_parser = subparsers.add_parser('report', help='Generate reports')
    report_parser.add_argument('report_type', choices=['daily', 'weekly'], help='Report type')
    report_parser.add_argument('--site', default='all', help='Site domain (default: all)')
    report_parser.add_argument('--date', help='Specific date (YYYY-MM-DD, default: yesterday)')
    report_parser.set_defaults(func=cmd_report)

    # anomalies command
    anomalies_parser = subparsers.add_parser('anomalies', help='Manage anomalies')
    anomalies_parser.add_argument('action', choices=['list', 'acknowledge', 'detect'],
                                  help='Action to perform')
    anomalies_parser.add_argument('--id', type=int, help='Anomaly ID (for acknowledge)')
    anomalies_parser.add_argument('--site', default='all', help='Site domain (default: all)')
    anomalies_parser.add_argument('--hours', type=int, default=24, help='Look back hours (default: 24)')
    anomalies_parser.add_argument('--severity', choices=['low', 'medium', 'high', 'critical'],
                                  help='Minimum severity')
    anomalies_parser.add_argument('--send-alerts', action='store_true',
                                  help='Send email alerts for detected anomalies')
    anomalies_parser.set_defaults(func=cmd_anomalies)

    # health command
    health_parser = subparsers.add_parser('health', help='Show system health')
    health_parser.add_argument('--collectors', action='store_true',
                               help='Test all collectors')
    health_parser.set_defaults(func=cmd_health)

    # validate-credentials command
    validate_parser = subparsers.add_parser('validate-credentials',
                                           help='Validate API credentials')
    validate_parser.set_defaults(func=cmd_validate_credentials)

    # aggregate-daily command
    aggregate_parser = subparsers.add_parser('aggregate-daily',
                                            help='Run daily aggregation')
    aggregate_parser.add_argument('--date', help='Specific date (YYYY-MM-DD, default: yesterday)')
    aggregate_parser.add_argument('--backfill', action='store_true',
                                 help='Backfill multiple days')
    aggregate_parser.add_argument('--days', type=int, default=7,
                                 help='Days to backfill (default: 7)')
    aggregate_parser.set_defaults(func=cmd_aggregate)

    # test-alert command
    test_alert_parser = subparsers.add_parser('test-alert',
                                             help='Send a test alert email')
    test_alert_parser.set_defaults(func=cmd_test_alert)

    # Parse arguments
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 1

    # Execute command
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nInterrupted by user")
        return 130
    except Exception as e:
        logger.exception(f"Error executing command: {e}")
        print(f"\nError: {e}")
        return 1


if __name__ == '__main__':
    sys.exit(main())
