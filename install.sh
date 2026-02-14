#!/bin/bash

# Traffic Monitor Installation Script

set -e  # Exit on error

echo "================================================================================"
echo "Traffic Monitor Installation"
echo "================================================================================"
echo

# Check if running from correct directory
if [ ! -f "install.sh" ]; then
    echo "Error: Please run this script from /opt/agents/traffic-monitor directory"
    exit 1
fi

# Check if virtual environment exists
if [ ! -d "/opt/agents/venv" ]; then
    echo "Error: Virtual environment not found at /opt/agents/venv"
    echo "Please create it first: python3 -m venv /opt/agents/venv"
    exit 1
fi

# Activate virtual environment
echo "Activating virtual environment..."
source /opt/agents/venv/bin/activate

# Install Python dependencies
echo
echo "Installing Python dependencies..."
pip install --upgrade pip

# Install required packages
pip install mysql-connector-python==9.1.0
pip install google-auth==2.36.0
pip install google-auth-oauthlib==1.2.1
pip install google-api-python-client==2.154.0
pip install rich==13.9.4
pip install requests

echo "✓ Python dependencies installed"

# Create necessary directories
echo
echo "Creating directories..."
mkdir -p logs
mkdir -p data/backups
mkdir -p config

echo "✓ Directories created"

# Set permissions
echo
echo "Setting permissions..."
chmod +x cli.py
chmod +x orchestrator.py
chmod +x setup_db.py
chmod 600 config/.env 2>/dev/null || true

echo "✓ Permissions set"

# Check for MySQL
echo
echo "Checking for MySQL..."
if ! command -v mysql &> /dev/null; then
    echo "Warning: MySQL client not found. You may need to install it:"
    echo "  Ubuntu/Debian: sudo apt-get install mysql-client"
    echo "  CentOS/RHEL: sudo yum install mysql"
else
    echo "✓ MySQL client found"
fi

# Instructions
echo
echo "================================================================================"
echo "Installation Complete!"
echo "================================================================================"
echo
echo "Next steps:"
echo
echo "1. Set up the database:"
echo "   python3 setup_db.py"
echo
echo "2. Add API credentials to /opt/agents/.env"
echo
echo "3. If using Google Search Console, place your service account JSON at:"
echo "   /opt/agents/traffic-monitor/config/gsc-service-account.json"
echo
echo "4. Validate credentials:"
echo "   python3 cli.py validate-credentials"
echo
echo "5. Test collection:"
echo "   python3 cli.py collect"
echo
echo "6. Set up cron jobs (optional):"
echo "   # Hourly collection"
echo "   0 * * * * cd /opt/agents/traffic-monitor && /opt/agents/venv/bin/python3 orchestrator.py >> logs/cron.log 2>&1"
echo
echo "   # Daily aggregation (1 AM)"
echo "   0 1 * * * cd /opt/agents/traffic-monitor && /opt/agents/venv/bin/python3 cli.py aggregate-daily >> logs/daily_aggregate.log 2>&1"
echo
echo "================================================================================"
echo

deactivate
