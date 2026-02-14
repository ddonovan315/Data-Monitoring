# Traffic Monitor Deployment Guide

## Implementation Complete ✓

All 15 planned tasks have been implemented:

1. ✅ Project directory structure and configuration
2. ✅ Core database layer (MySQL with connection pooling)
3. ✅ Configuration loader and exception handling
4. ✅ Base collector with retry logic
5. ✅ Cloudflare collector (GraphQL API)
6. ✅ Google Search Console collector (OAuth2)
7. ✅ Bing Webmaster Tools collector
8. ✅ Orchestrator for hourly collection
9. ✅ Anomaly detection system (3 algorithms)
10. ✅ Daily aggregation system
11. ✅ CLI reporter with rich formatting
12. ✅ Email notification system (SendGrid)
13. ✅ CLI interface (13 commands)
14. ✅ Database schema and setup script
15. ✅ Installation and deployment scripts

## Pre-Deployment Checklist

### 1. System Requirements

- [ ] Python 3.8+ installed
- [ ] MySQL 8.0+ installed and running
- [ ] Virtual environment at `/opt/agents/venv`
- [ ] MySQL root access for database setup

### 2. API Credentials Required

You'll need the following credentials:

#### Cloudflare
- [ ] API Token with Analytics:Read permission
- [ ] Zone IDs for all 3 sites

#### Google Search Console
- [ ] Service account JSON key file
- [ ] Service account granted access to all GSC properties

#### Bing Webmaster Tools
- [ ] API Key

#### SendGrid
- [ ] API Key (likely already configured in existing .env)

## Deployment Steps

### Step 1: Install Dependencies

```bash
cd /opt/agents/traffic-monitor
./install.sh
```

This will:
- Install all Python packages
- Create necessary directories
- Set proper permissions

### Step 2: Set Up Database

```bash
python3 setup_db.py
```

This interactive script will:
- Create the `traffic_monitor` database
- Create the `traffic_monitor_user` with limited permissions
- Generate a secure password
- Execute the schema (9 tables)
- Insert initial site configuration
- Display environment variables to add

### Step 3: Configure Environment Variables

Add the output from `setup_db.py` to `/opt/agents/.env`:

```bash
# Add these to /opt/agents/.env

# MySQL Database for Traffic Monitor
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_DATABASE=traffic_monitor
MYSQL_USER=traffic_monitor_user
MYSQL_PASSWORD=<generated_password>

# Cloudflare API
CF_API_TOKEN=<your_cloudflare_api_token>
CF_ZONE_HOMEESSENTIALS=<zone_id_1>
CF_ZONE_DIGITALWELLNESS=<zone_id_2>
CF_ZONE_HONESTREVIEW=<zone_id_3>

# Google Search Console
GSC_SERVICE_ACCOUNT_JSON=/opt/agents/traffic-monitor/config/gsc-service-account.json

# Bing Webmaster Tools
BING_API_KEY=<your_bing_api_key>

# SendGrid (if not already present)
SENDGRID_API_KEY=<your_sendgrid_api_key>
```

### Step 4: Add GSC Service Account

Place your Google Search Console service account JSON file at:

```bash
/opt/agents/traffic-monitor/config/gsc-service-account.json
```

Ensure proper permissions:

```bash
chmod 600 /opt/agents/traffic-monitor/config/gsc-service-account.json
```

### Step 5: Validate Credentials

```bash
cd /opt/agents/traffic-monitor
python3 cli.py validate-credentials
```

This will test all API connections for all sites. You should see:
- ✓ Cloudflare credentials valid
- ✓ GSC credentials valid
- ✓ Bing credentials valid

For all 3 sites.

### Step 6: Test Initial Collection

Run a test collection:

```bash
python3 cli.py collect
```

This will:
- Collect data from all 3 sites
- Store data in MySQL
- Log results
- Take about 1-2 minutes

Check results:

```bash
# View system health
python3 cli.py health

# View collection logs
tail -50 logs/traffic_monitor.log
```

### Step 7: Run Daily Aggregation

Since this is initial setup, backfill the last 7 days:

```bash
python3 cli.py aggregate-daily --backfill --days 7
```

### Step 8: Test Anomaly Detection

Run anomaly detection:

```bash
python3 cli.py anomalies detect
```

View detected anomalies:

```bash
python3 cli.py anomalies list
```

### Step 9: Test Email Alerts

Send a test email:

```bash
python3 cli.py test-alert
```

Check that you receive the email at `dave@donovan.ooo`.

### Step 10: Set Up Cron Jobs

Edit crontab:

```bash
crontab -e
```

Add these lines:

```cron
# Traffic Monitor - Hourly Collection
0 * * * * cd /opt/agents/traffic-monitor && /opt/agents/venv/bin/python3 orchestrator.py >> logs/cron.log 2>&1

# Traffic Monitor - Daily Aggregation (1 AM)
0 1 * * * cd /opt/agents/traffic-monitor && /opt/agents/venv/bin/python3 cli.py aggregate-daily >> logs/daily_aggregate.log 2>&1

# Traffic Monitor - Anomaly Detection (every 6 hours)
0 */6 * * * cd /opt/agents/traffic-monitor && /opt/agents/venv/bin/python3 cli.py anomalies detect --send-alerts >> logs/anomaly_detection.log 2>&1

# Traffic Monitor - Weekly Report (Monday 9 AM)
0 9 * * 1 cd /opt/agents/traffic-monitor && /opt/agents/venv/bin/python3 cli.py report weekly >> logs/weekly_report.log 2>&1
```

## Post-Deployment Verification

### After 1 Hour

Check that the first hourly collection ran:

```bash
# Check cron log
tail -50 logs/cron.log

# View system health
python3 cli.py health

# Check database
mysql -u traffic_monitor_user -p traffic_monitor -e "SELECT COUNT(*) FROM cloudflare_metrics;"
```

### After 24 Hours

Check data completeness:

```bash
# View daily summary
python3 cli.py report daily

# Check all sites
python3 cli.py report daily --site all

# View trends
python3 cli.py report weekly
```

Expected data completeness should be >90%.

### After 1 Week

Review anomaly detection:

```bash
# List all anomalies
python3 cli.py anomalies list --hours 168

# Check false positive rate
python3 cli.py anomalies list --severity high
```

## Monitoring and Maintenance

### Daily Checks

Monitor via email alerts - you'll receive notifications for:
- Critical system failures
- High/critical severity anomalies
- >50% traffic drops
- Indexing issues

### Weekly Checks

```bash
# Check log sizes
du -h logs/

# Review system health
python3 cli.py health

# Check data completeness
python3 cli.py report weekly
```

### Monthly Tasks

1. **Database size**: Check growth rate
   ```bash
   mysql -u traffic_monitor_user -p traffic_monitor -e "
   SELECT table_name,
          ROUND(((data_length + index_length) / 1024 / 1024), 2) AS size_mb
   FROM information_schema.tables
   WHERE table_schema = 'traffic_monitor'
   ORDER BY size_mb DESC;"
   ```

2. **Review anomaly thresholds**: Adjust in `config/config.json` if needed

3. **Rotate API credentials**: Best practice every 6-12 months

4. **Test backup/restore**: Ensure MySQL backups are working

### Log Rotation

Logs are automatically rotated:
- Max size: 10MB per file
- Backup count: 5 files
- Total max: ~50MB per log

## Troubleshooting

### Collection Failures

**Problem**: Collectors failing

**Solution**:
```bash
# Check credentials
python3 cli.py validate-credentials

# Check logs
tail -100 logs/traffic_monitor.log

# Test individual collector
python3 cli.py health --collectors
```

### Missing Data

**Problem**: Data completeness <90%

**Solution**:
```bash
# Check recent collection attempts
python3 cli.py health

# Backfill if needed
python3 cli.py aggregate-daily --backfill --days 3

# Check for specific errors
grep ERROR logs/traffic_monitor.log | tail -20
```

### Anomaly Alert Spam

**Problem**: Too many false positive alerts

**Solution**: Edit `config/config.json` and adjust:
```json
{
  "anomaly_detection": {
    "threshold_drop_pct": 60.0,  // Increase from 50%
    "sigma_threshold": 3.0,       // Increase from 2.5
    "min_severity_for_email": "critical"  // Only critical alerts
  }
}
```

Then reload (no restart needed):
```bash
python3 -c "from core import reload_config; reload_config()"
```

### Database Connection Issues

**Problem**: Can't connect to MySQL

**Solution**:
```bash
# Test connection
mysql -u traffic_monitor_user -p traffic_monitor

# Check MySQL is running
sudo systemctl status mysql

# Check config
python3 -c "from core import get_config; print(get_config().get_database_config())"
```

## Performance Optimization

### Database Indexes

Already optimized with indexes on:
- `(site_id, metric_timestamp)` - Fast time-series queries
- `(site_id, metric_date)` - Fast daily lookups
- `(detected_at)` - Fast anomaly queries
- `(status)` - Fast filtering

### Query Performance

Monitor slow queries:
```sql
-- Enable slow query log
SET GLOBAL slow_query_log = 'ON';
SET GLOBAL long_query_time = 2;

-- Check slow queries
SELECT * FROM mysql.slow_log ORDER BY start_time DESC LIMIT 10;
```

### Storage Management

Archive old data (optional):
```sql
-- Move data older than 90 days to archive tables
-- (Implement custom archival script if needed)
```

## Security Checklist

- [✓] Database user has minimal permissions (no DROP, no GRANT)
- [✓] Strong auto-generated password (20+ chars)
- [✓] .env file permissions: 600
- [✓] API tokens are read-only where possible
- [✓] No PII stored (only aggregate metrics)
- [ ] Enable MySQL SSL if remote access needed
- [ ] Rotate API credentials every 6-12 months

## Success Metrics

After 1 week of operation, you should see:

- ✅ Data completeness: >95%
- ✅ Collection success rate: >98%
- ✅ Anomaly false positive rate: <10%
- ✅ Email alerts: 0-5 per week (depending on traffic)
- ✅ System uptime: 100%

## Support

For issues:

1. Check logs: `logs/traffic_monitor.log`
2. View system health: `python3 cli.py health`
3. Check recent collection attempts in database
4. Review this deployment guide

## Next Steps

Once deployed and verified:

1. Monitor for 1 week to establish baselines
2. Tune anomaly detection thresholds if needed
3. Add more metrics to monitor (see `config.json`)
4. Set up MySQL backups
5. Consider adding Slack notifications (extend `email_notifier.py`)

---

**Deployment Status**: Ready for production ✓

**Estimated Setup Time**: 30-45 minutes

**Estimated Testing Time**: 24-48 hours

**Go-Live Date**: After successful 24-hour test period
