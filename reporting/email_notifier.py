"""
Email notification system using SendGrid.
"""

import logging
from datetime import datetime
from typing import Dict, List

import requests

from core import get_config, get_database

logger = logging.getLogger(__name__)


class EmailNotifier:
    """Send email alerts using SendGrid API."""

    def __init__(self):
        """Initialize email notifier."""
        self.config = get_config()
        self.db = get_database()

        # Get alerting config
        alert_config = self.config.get_alerting_config()

        self.enabled = alert_config.get('email_enabled', True)
        self.api_key = alert_config.get('sendgrid_api_key')
        self.email_from = alert_config.get('email_from')
        self.email_to = alert_config.get('email_to')
        self.min_severity = alert_config.get('min_severity_for_email', 'high')

        if not self.api_key:
            logger.warning("SendGrid API key not configured, email alerts disabled")
            self.enabled = False

    def send_anomaly_alerts(self, anomalies: List[Dict]) -> int:
        """
        Send email alerts for detected anomalies.

        Args:
            anomalies: List of anomaly dictionaries

        Returns:
            Number of alerts sent
        """
        if not self.enabled:
            logger.info("Email alerts disabled")
            return 0

        if not anomalies:
            logger.info("No anomalies to alert")
            return 0

        # Filter by minimum severity
        severity_order = {'low': 1, 'medium': 2, 'high': 3, 'critical': 4}
        min_level = severity_order.get(self.min_severity, 2)

        filtered_anomalies = [
            a for a in anomalies
            if severity_order.get(a['severity'], 0) >= min_level
        ]

        if not filtered_anomalies:
            logger.info(f"No anomalies meet minimum severity threshold ({self.min_severity})")
            return 0

        # Group anomalies by site
        by_site = {}
        for anomaly in filtered_anomalies:
            site_domain = anomaly['site_domain']
            if site_domain not in by_site:
                by_site[site_domain] = []
            by_site[site_domain].append(anomaly)

        # Send one email per site
        alerts_sent = 0

        for site_domain, site_anomalies in by_site.items():
            try:
                self._send_site_alert(site_domain, site_anomalies)
                alerts_sent += 1

                # Record alert in database
                for anomaly in site_anomalies:
                    if 'anomaly_id' in anomaly:
                        self.db.record_alert_sent(
                            anomaly['anomaly_id'],
                            'email',
                            self.email_to,
                            'sent'
                        )

            except Exception as e:
                logger.error(f"Failed to send alert for {site_domain}: {e}")

                # Record failure
                for anomaly in site_anomalies:
                    if 'anomaly_id' in anomaly:
                        self.db.record_alert_sent(
                            anomaly['anomaly_id'],
                            'email',
                            self.email_to,
                            'failed'
                        )

        return alerts_sent

    def _send_site_alert(self, site_domain: str, anomalies: List[Dict]):
        """
        Send alert email for a site's anomalies.

        Args:
            site_domain: Site domain
            anomalies: List of anomalies for this site
        """
        # Get highest severity
        severity_order = {'low': 1, 'medium': 2, 'high': 3, 'critical': 4}
        max_severity = max(a['severity'] for a in anomalies)

        # Build subject
        severity_icon = {
            'critical': '🔴',
            'high': '🟠',
            'medium': '🟡',
            'low': '🔵'
        }.get(max_severity, '⚪')

        subject = f"{severity_icon} Traffic Alert: {site_domain} - {len(anomalies)} anomalies detected"

        # Build HTML body
        body = self._build_html_body(site_domain, anomalies)

        # Send email
        self.send_email(subject, body)

        logger.info(f"Alert email sent for {site_domain} with {len(anomalies)} anomalies")

    def _build_html_body(self, site_domain: str, anomalies: List[Dict]) -> str:
        """
        Build HTML email body.

        Args:
            site_domain: Site domain
            anomalies: List of anomalies

        Returns:
            HTML string
        """
        # Sort by severity
        severity_order = {'critical': 4, 'high': 3, 'medium': 2, 'low': 1}
        sorted_anomalies = sorted(
            anomalies,
            key=lambda a: severity_order.get(a['severity'], 0),
            reverse=True
        )

        # Build table rows
        rows = []
        for anomaly in sorted_anomalies:
            severity_color = {
                'critical': '#dc2626',
                'high': '#ea580c',
                'medium': '#ca8a04',
                'low': '#2563eb'
            }.get(anomaly['severity'], '#6b7280')

            rows.append(f"""
                <tr>
                    <td style="padding: 8px; border: 1px solid #e5e7eb; background-color: {severity_color}; color: white; font-weight: bold; text-transform: uppercase;">
                        {anomaly['severity']}
                    </td>
                    <td style="padding: 8px; border: 1px solid #e5e7eb;">
                        {anomaly['metric_name']}
                    </td>
                    <td style="padding: 8px; border: 1px solid #e5e7eb;">
                        {anomaly['anomaly_type']}
                    </td>
                    <td style="padding: 8px; border: 1px solid #e5e7eb; text-align: right;">
                        {anomaly['deviation_pct']:.1f}%
                    </td>
                    <td style="padding: 8px; border: 1px solid #e5e7eb; text-align: right;">
                        {anomaly['metric_value']:.0f}
                    </td>
                    <td style="padding: 8px; border: 1px solid #e5e7eb; text-align: right;">
                        {anomaly['expected_value']:.0f}
                    </td>
                </tr>
            """)

        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
        </head>
        <body style="font-family: Arial, sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; background-color: #f9fafb;">
            <div style="background-color: white; border-radius: 8px; padding: 24px; box-shadow: 0 1px 3px rgba(0,0,0,0.1);">
                <h1 style="color: #111827; margin-top: 0;">Traffic Monitoring Alert</h1>

                <p style="color: #374151; font-size: 16px;">
                    <strong>Site:</strong> {site_domain}<br>
                    <strong>Time:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} UTC<br>
                    <strong>Anomalies Detected:</strong> {len(anomalies)}
                </p>

                <h2 style="color: #111827; margin-top: 32px;">Anomaly Details</h2>

                <table style="width: 100%; border-collapse: collapse; margin-top: 16px;">
                    <thead>
                        <tr style="background-color: #f3f4f6;">
                            <th style="padding: 12px 8px; border: 1px solid #e5e7eb; text-align: left;">Severity</th>
                            <th style="padding: 12px 8px; border: 1px solid #e5e7eb; text-align: left;">Metric</th>
                            <th style="padding: 12px 8px; border: 1px solid #e5e7eb; text-align: left;">Type</th>
                            <th style="padding: 12px 8px; border: 1px solid #e5e7eb; text-align: right;">Deviation</th>
                            <th style="padding: 12px 8px; border: 1px solid #e5e7eb; text-align: right;">Current</th>
                            <th style="padding: 12px 8px; border: 1px solid #e5e7eb; text-align: right;">Expected</th>
                        </tr>
                    </thead>
                    <tbody>
                        {''.join(rows)}
                    </tbody>
                </table>

                <div style="margin-top: 32px; padding: 16px; background-color: #f3f4f6; border-radius: 6px;">
                    <p style="color: #6b7280; font-size: 14px; margin: 0;">
                        This is an automated alert from the Traffic Monitoring System.
                        For more details, check the system logs or run the CLI reporter.
                    </p>
                </div>
            </div>
        </body>
        </html>
        """

        return html

    def send_email(self, subject: str, body: str, recipient: str = None):
        """
        Send an email via SendGrid API.

        Args:
            subject: Email subject
            body: HTML email body
            recipient: Recipient email (defaults to configured email_to)
        """
        if not self.enabled:
            raise Exception("Email notifications are disabled")

        if recipient is None:
            recipient = self.email_to

        url = "https://api.sendgrid.com/v3/mail/send"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "personalizations": [
                {
                    "to": [{"email": recipient}],
                    "subject": subject
                }
            ],
            "from": {"email": self.email_from},
            "content": [
                {
                    "type": "text/html",
                    "value": body
                }
            ]
        }

        response = requests.post(url, json=payload, headers=headers, timeout=10)

        if response.status_code not in [200, 202]:
            raise Exception(f"SendGrid API error: {response.status_code} - {response.text}")

        logger.info(f"Email sent to {recipient}: {subject}")

    def send_alert(self, subject: str, body: str, severity: str = 'medium'):
        """
        Send a generic alert email.

        Args:
            subject: Email subject
            body: HTML body
            severity: Severity level
        """
        if not self.enabled:
            logger.warning("Email alerts disabled, skipping")
            return

        # Always send critical alerts
        severity_order = {'low': 1, 'medium': 2, 'high': 3, 'critical': 4}
        min_level = severity_order.get(self.min_severity, 2)

        if severity_order.get(severity, 0) < min_level:
            logger.info(f"Alert severity ({severity}) below threshold ({self.min_severity}), skipping")
            return

        self.send_email(subject, body)


def send_test_alert():
    """Send a test alert email."""
    notifier = EmailNotifier()

    subject = "Test Alert from Traffic Monitor"
    body = """
    <html>
    <body>
        <h2>Test Alert</h2>
        <p>This is a test email from the Traffic Monitoring System.</p>
        <p>If you received this, email notifications are working correctly.</p>
    </body>
    </html>
    """

    notifier.send_email(subject, body)
    print("Test alert sent successfully")
