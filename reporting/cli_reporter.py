"""
CLI reporter with rich formatting for displaying traffic data.
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich import box

from core import get_database, get_config

logger = logging.getLogger(__name__)


class CLIReporter:
    """Generate formatted CLI reports using rich library."""

    def __init__(self):
        """Initialize CLI reporter."""
        self.config = get_config()
        self.db = get_database()
        self.console = Console()

    def show_daily_summary(self, site_domain: str = None, date: datetime.date = None):
        """
        Show daily summary for a site or all sites.

        Args:
            site_domain: Specific site domain (None for all sites)
            date: Specific date (None for yesterday)
        """
        if date is None:
            date = (datetime.now() - timedelta(days=1)).date()

        self.console.print(f"\n[bold]Traffic Summary for {date}[/bold]\n")

        # Get sites to display
        if site_domain:
            site = self.db.get_site_by_domain(site_domain)
            if not site:
                self.console.print(f"[red]Site not found: {site_domain}[/red]")
                return
            sites = [site]
        else:
            sites = self.db.get_active_sites()

        # Create summary table
        table = Table(title=f"Daily Metrics - {date}", box=box.ROUNDED)

        table.add_column("Site", style="cyan", no_wrap=True)
        table.add_column("CF Requests", justify="right", style="green")
        table.add_column("CF Visitors", justify="right", style="green")
        table.add_column("GSC Clicks", justify="right", style="blue")
        table.add_column("GSC Impr", justify="right", style="blue")
        table.add_column("Bing Clicks", justify="right", style="magenta")
        table.add_column("Indexed", justify="right", style="yellow")
        table.add_column("Complete", justify="right")

        for site in sites:
            # Get daily aggregate
            aggregates = self.db.get_daily_aggregates(site['id'], date, date)

            if aggregates:
                agg = aggregates[0]

                # Calculate percentage changes
                prev_date = date - timedelta(days=1)
                prev_aggregates = self.db.get_daily_aggregates(site['id'], prev_date, prev_date)

                cf_change = self._calculate_change(
                    agg.get('cf_total_requests', 0),
                    prev_aggregates[0].get('cf_total_requests', 0) if prev_aggregates else 0
                )

                gsc_change = self._calculate_change(
                    agg.get('gsc_clicks', 0),
                    prev_aggregates[0].get('gsc_clicks', 0) if prev_aggregates else 0
                )

                # Format values with change indicators
                cf_requests = self._format_value_with_change(
                    agg.get('cf_total_requests', 0), cf_change
                )
                cf_visitors = self._format_number(agg.get('cf_unique_visitors', 0))
                gsc_clicks = self._format_value_with_change(
                    agg.get('gsc_clicks', 0), gsc_change
                )
                gsc_impressions = self._format_number(agg.get('gsc_impressions', 0))
                bing_clicks = self._format_number(agg.get('bing_clicks', 0))
                indexed_pages = self._format_number(agg.get('bing_indexed_pages', 0))
                completeness = f"{agg.get('data_completeness', 0):.0f}%"

                table.add_row(
                    site['domain'],
                    cf_requests,
                    cf_visitors,
                    gsc_clicks,
                    gsc_impressions,
                    bing_clicks,
                    indexed_pages,
                    completeness
                )
            else:
                table.add_row(
                    site['domain'],
                    "[dim]No data[/dim]",
                    "[dim]No data[/dim]",
                    "[dim]No data[/dim]",
                    "[dim]No data[/dim]",
                    "[dim]No data[/dim]",
                    "[dim]No data[/dim]",
                    "[dim]N/A[/dim]"
                )

        self.console.print(table)

    def show_anomalies(self, hours: int = 24, min_severity: str = None, site_domain: str = None):
        """
        Show recent anomalies.

        Args:
            hours: Look back hours
            min_severity: Minimum severity to show
            site_domain: Filter by site domain
        """
        self.console.print(f"\n[bold]Anomalies (Last {hours}h)[/bold]\n")

        # Get site ID if domain specified
        site_id = None
        if site_domain:
            site = self.db.get_site_by_domain(site_domain)
            if site:
                site_id = site['id']

        # Get recent anomalies
        anomalies = self.db.get_recent_anomalies(site_id, hours, min_severity)

        if not anomalies:
            self.console.print("[green]✓ No anomalies detected[/green]\n")
            return

        # Group by severity
        by_severity = {
            'critical': [],
            'high': [],
            'medium': [],
            'low': []
        }

        for anomaly in anomalies:
            severity = anomaly['severity']
            if severity in by_severity:
                by_severity[severity].append(anomaly)

        # Display by severity
        for severity in ['critical', 'high', 'medium', 'low']:
            if not by_severity[severity]:
                continue

            severity_color = self._get_severity_color(severity)
            severity_icon = self._get_severity_icon(severity)

            panel_title = f"{severity_icon} {severity.upper()} Anomalies ({len(by_severity[severity])})"

            for anomaly in by_severity[severity]:
                content = self._format_anomaly(anomaly)

                panel = Panel(
                    content,
                    title=panel_title,
                    border_style=severity_color,
                    box=box.ROUNDED
                )

                self.console.print(panel)

    def show_trends(self, site_domain: str, days: int = 7):
        """
        Show trends for a site.

        Args:
            site_domain: Site domain
            days: Number of days to show
        """
        site = self.db.get_site_by_domain(site_domain)
        if not site:
            self.console.print(f"[red]Site not found: {site_domain}[/red]")
            return

        site_id = site['id']

        self.console.print(f"\n[bold]Trends for {site['display_name']} (Last {days} days)[/bold]\n")

        # Get daily aggregates
        start_date = datetime.now().date() - timedelta(days=days)
        end_date = datetime.now().date()

        aggregates = self.db.get_daily_aggregates(site_id, start_date, end_date)

        if not aggregates:
            self.console.print("[yellow]No data available[/yellow]\n")
            return

        # Reverse to show oldest first
        aggregates = list(reversed(aggregates))

        # Create trends table
        table = Table(title=f"{site['display_name']} - Daily Trends", box=box.ROUNDED)

        table.add_column("Date", style="cyan")
        table.add_column("CF Requests", justify="right", style="green")
        table.add_column("GSC Clicks", justify="right", style="blue")
        table.add_column("Bing Clicks", justify="right", style="magenta")
        table.add_column("Indexed", justify="right", style="yellow")
        table.add_column("Complete", justify="right")

        for i, agg in enumerate(aggregates):
            date_str = agg['aggregate_date'].strftime('%Y-%m-%d')

            # Calculate change from previous day
            if i > 0:
                prev_agg = aggregates[i - 1]
                cf_change = self._calculate_change(
                    agg.get('cf_total_requests', 0),
                    prev_agg.get('cf_total_requests', 0)
                )
                gsc_change = self._calculate_change(
                    agg.get('gsc_clicks', 0),
                    prev_agg.get('gsc_clicks', 0)
                )
            else:
                cf_change = 0
                gsc_change = 0

            cf_requests = self._format_value_with_change(agg.get('cf_total_requests', 0), cf_change)
            gsc_clicks = self._format_value_with_change(agg.get('gsc_clicks', 0), gsc_change)
            bing_clicks = self._format_number(agg.get('bing_clicks', 0))
            indexed = self._format_number(agg.get('bing_indexed_pages', 0))
            complete = f"{agg.get('data_completeness', 0):.0f}%"

            table.add_row(date_str, cf_requests, gsc_clicks, bing_clicks, indexed, complete)

        self.console.print(table)

    def show_health_status(self):
        """Show system health status."""
        self.console.print("\n[bold]System Health Status[/bold]\n")

        # Get last collection run
        query = """
            SELECT *
            FROM collection_runs
            ORDER BY started_at DESC
            LIMIT 1
        """
        last_run = self.db.execute_query(query, fetch_one=True)

        if last_run:
            status = last_run['status']
            status_color = 'green' if status == 'completed' else ('yellow' if status == 'partial' else 'red')
            status_icon = '✓' if status == 'completed' else ('⚠' if status == 'partial' else '✗')

            self.console.print(f"Last Run: {last_run['started_at']}")
            self.console.print(f"Status: [{status_color}]{status_icon} {status.upper()}[/{status_color}]")
            self.console.print(f"Sites: {last_run['sites_succeeded']}/{last_run['sites_attempted']}")

        # Get recent collection attempts
        query = """
            SELECT collector_name, status, COUNT(*) as count
            FROM collection_attempts
            WHERE attempted_at >= DATE_SUB(NOW(), INTERVAL 24 HOUR)
            GROUP BY collector_name, status
        """
        attempts = self.db.execute_query(query)

        if attempts:
            self.console.print("\n[bold]Last 24h Collection Attempts:[/bold]")

            table = Table(box=box.SIMPLE)
            table.add_column("Collector")
            table.add_column("Success", justify="right", style="green")
            table.add_column("Failed", justify="right", style="red")

            stats = {}
            for attempt in attempts:
                collector = attempt['collector_name']
                if collector not in stats:
                    stats[collector] = {'success': 0, 'failed': 0}
                stats[collector][attempt['status']] = attempt['count']

            for collector, counts in stats.items():
                table.add_row(
                    collector.upper(),
                    str(counts.get('success', 0)),
                    str(counts.get('failed', 0))
                )

            self.console.print(table)

    def _format_number(self, value: float) -> str:
        """Format a number with appropriate suffix."""
        if value >= 1_000_000:
            return f"{value / 1_000_000:.1f}M"
        elif value >= 1_000:
            return f"{value / 1_000:.1f}K"
        else:
            return f"{value:.0f}"

    def _calculate_change(self, current: float, previous: float) -> float:
        """Calculate percentage change."""
        if previous == 0:
            return 0
        return ((current - previous) / previous) * 100

    def _format_value_with_change(self, value: float, change_pct: float) -> str:
        """Format value with change indicator."""
        formatted_value = self._format_number(value)

        if abs(change_pct) < 1:
            return formatted_value

        if change_pct > 0:
            return f"{formatted_value} [green]↑{change_pct:.0f}%[/green]"
        else:
            return f"{formatted_value} [red]↓{abs(change_pct):.0f}%[/red]"

    def _get_severity_color(self, severity: str) -> str:
        """Get color for severity level."""
        colors = {
            'critical': 'red',
            'high': 'orange1',
            'medium': 'yellow',
            'low': 'blue'
        }
        return colors.get(severity, 'white')

    def _get_severity_icon(self, severity: str) -> str:
        """Get icon for severity level."""
        icons = {
            'critical': '🔴',
            'high': '🟠',
            'medium': '🟡',
            'low': '🔵'
        }
        return icons.get(severity, '⚪')

    def _format_anomaly(self, anomaly: Dict) -> str:
        """Format anomaly details."""
        lines = []

        lines.append(f"[bold]{anomaly['display_name']}[/bold] ({anomaly['domain']})")
        lines.append(f"Metric: {anomaly['metric_name']}")
        lines.append(f"Type: {anomaly['anomaly_type']}")
        lines.append(f"Detected: {anomaly['detected_at'].strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"Current: {anomaly['metric_value']:.0f}")
        lines.append(f"Expected: {anomaly['expected_value']:.0f}")
        lines.append(f"Deviation: {anomaly['deviation_pct']:.1f}%")

        return "\n".join(lines)
