# Multi-Site Traffic Monitoring System

A comprehensive traffic monitoring system that tracks metrics across 3 WordPress sites from multiple data sources:

- **Cloudflare Analytics**: Hourly metrics (requests, bandwidth, threats, cache stats)
- **Google Search Console**: Daily search metrics (impressions, clicks, CTR, position)
- **Bing Webmaster Tools**: Daily search metrics + indexing health

## Features

- ✅ Hourly data collection from 3 platforms
- ✅ MySQL 8 storage with optimized schema
- ✅ Anomaly detection (>50% traffic drops, indexing issues)
- ✅ Email alerts via SendGrid
- ✅ Rich CLI reporting interface
- ✅ Graceful partial failure handling
- ✅ Historical trend analysis
- ✅ Data completeness tracking

## Installation

1. Run the installation script:
   ```bash
   cd /opt/agents/traffic-monitor
   ./install.sh
   ```

2. Set up the database:
   ```bash
   python3 setup_db.py
   ```

3. Add API credentials to `/opt/agents/.env` (see setup_db.py output)

4. Place GSC service account JSON at:
   ```
   /opt/agents/traffic-monitor/config/gsc-service-account.json
   ```

5. Validate credentials:
   ```bash
   python3 cli.py validate-credentials
   ```

## Usage

### Run Data Collection
```bash
python3 cli.py collect                    # Collect from all sites
python3 orchestrator.py                   # Same as above
```

### View Reports
```bash
python3 cli.py report daily               # Yesterday's summary
python3 cli.py report daily --site homeessentialslab.com  # Specific site
python3 cli.py report weekly              # 7-day trends
```

### Check Anomalies
```bash
python3 cli.py anomalies list             # Show recent anomalies
python3 cli.py anomalies list --severity high  # High+ severity only
python3 cli.py anomalies detect           # Run anomaly detection
python3 cli.py anomalies detect --send-alerts  # Detect and send emails
```

### System Health
```bash
python3 cli.py health                     # Show collection status
python3 cli.py health --collectors        # Test API connections
```

### Daily Aggregation
```bash
python3 cli.py aggregate-daily            # Aggregate yesterday
python3 cli.py aggregate-daily --backfill --days 7  # Backfill 7 days
```

### Test Email Alerts
```bash
python3 cli.py test-alert
```

## Cron Jobs

Add to crontab:

```bash
# Hourly collection
0 * * * * cd /opt/agents/traffic-monitor && /opt/agents/venv/bin/python3 orchestrator.py >> logs/cron.log 2>&1

# Daily aggregation (1 AM)
0 1 * * * cd /opt/agents/traffic-monitor && /opt/agents/venv/bin/python3 cli.py aggregate-daily >> logs/daily_aggregate.log 2>&1

# Weekly report (Monday 9 AM)
0 9 * * 1 cd /opt/agents/traffic-monitor && /opt/agents/venv/bin/python3 cli.py report weekly >> logs/weekly_report.log 2>&1
```

## Configuration

Edit `config/config.json` to customize:

- Anomaly detection thresholds (default: 50% drop)
- Collection retry settings
- Alert email recipients
- Metrics to monitor

## Database Schema

The system uses 9 MySQL tables:

1. **sites** - Site configuration
2. **cloudflare_metrics** - Hourly Cloudflare data
3. **gsc_metrics** - Daily GSC data
4. **bing_metrics** - Daily Bing data
5. **daily_aggregates** - Rollup table
6. **anomalies** - Detected anomalies
7. **alert_history** - Deduplication tracking
8. **collection_runs** - System health tracking
9. **collection_attempts** - Per-collector tracking

## Anomaly Detection

The system uses multiple algorithms:

1. **Threshold Detection**: Compare vs previous day (>50% drop)
2. **Rolling Average**: Z-score based on 7-day average (>2.5 sigma)
3. **Indexing Anomalies**: Detect >10% drops in indexed pages
4. **Crawl Error Spikes**: Alert on >2x average crawl errors

Severity levels:
- **Critical**: ≥75% deviation
- **High**: ≥50% deviation
- **Medium**: ≥30% deviation
- **Low**: <30% deviation

## Directory Structure

```
/opt/agents/traffic-monitor/
├── config/
│   ├── config.json          # Main configuration
│   └── .env                 # API credentials (symlink)
├── core/
│   ├── database.py          # MySQL operations
│   ├── config_loader.py     # Configuration management
│   └── exceptions.py        # Custom exceptions
├── collectors/
│   ├── base_collector.py    # Base class with retry logic
│   ├── cloudflare_collector.py
│   ├── gsc_collector.py
│   └── bing_collector.py
├── analysis/
│   ├── anomaly_detector.py  # Anomaly detection
│   └── aggregator.py        # Daily rollup
├── reporting/
│   ├── cli_reporter.py      # Rich CLI output
│   └── email_notifier.py    # SendGrid alerts
├── orchestrator.py          # Main hourly runner
├── cli.py                   # CLI interface
├── setup_db.py              # Database setup
├── schema.sql               # Database schema
└── logs/                    # Log files
```

## Troubleshooting

### Collection Failures

Check logs:
```bash
tail -f logs/traffic_monitor.log
```

View recent collection attempts:
```bash
python3 cli.py health
```

### API Credential Issues

Validate all credentials:
```bash
python3 cli.py validate-credentials
```

### Database Connection Issues

Test MySQL connection:
```bash
mysql -u traffic_monitor_user -p traffic_monitor
```

### Missing Data

Check data completeness:
```bash
python3 cli.py report daily
```

Run backfill if needed:
```bash
python3 cli.py aggregate-daily --backfill --days 7
```

## Maintenance

### Weekly Tasks
- Review anomaly false positive rate
- Check log file sizes: `du -h logs/`

### Monthly Tasks
- Review database size
- Test backup/restore
- Rotate API credentials

### Log Rotation

Logs are automatically rotated (5 files, 10MB each).

## Support

For issues or questions, check:
- System logs: `logs/traffic_monitor.log`
- Cron logs: `logs/cron.log`
- Collection attempts table in MySQL

## License

Internal use only.
