#!/bin/bash

# Helper script to push to GitHub
# This requires GitHub authentication to be configured

echo "================================================"
echo "Push Traffic Monitor to GitHub"
echo "================================================"
echo

# Check if we're in the right directory
if [ ! -f "cli.py" ]; then
    echo "Error: Please run this script from /opt/agents/traffic-monitor"
    exit 1
fi

# Check if git is initialized
if [ ! -d ".git" ]; then
    echo "Error: Git repository not initialized"
    exit 1
fi

# Show current status
echo "Git status:"
git status --short

echo
echo "Current branch:"
git branch --show-current

echo
echo "Remote repository:"
git remote -v

echo
echo "================================================"
echo "Ready to push. Choose authentication method:"
echo "================================================"
echo
echo "1. HTTPS (requires GitHub username and token)"
echo "   git remote set-url origin https://github.com/ddonovan315/Data-Monitoring.git"
echo "   git push -u origin main"
echo
echo "2. SSH (requires SSH key added to GitHub)"
echo "   git remote set-url origin git@github.com:ddonovan315/Data-Monitoring.git"
echo "   git push -u origin main"
echo
echo "3. GitHub CLI (if installed)"
echo "   gh repo set-default ddonovan315/Data-Monitoring"
echo "   git push -u origin main"
echo
echo "================================================"
echo

read -p "Enter choice (1, 2, or 3): " choice

case $choice in
    1)
        echo "Setting HTTPS remote..."
        git remote set-url origin https://github.com/ddonovan315/Data-Monitoring.git
        echo "Pushing to GitHub (you'll be prompted for credentials)..."
        git push -u origin main
        ;;
    2)
        echo "Setting SSH remote..."
        git remote set-url origin git@github.com:ddonovan315/Data-Monitoring.git
        echo "Pushing to GitHub..."
        git push -u origin main
        ;;
    3)
        echo "Using GitHub CLI..."
        gh repo set-default ddonovan315/Data-Monitoring
        git push -u origin main
        ;;
    *)
        echo "Invalid choice. Exiting."
        exit 1
        ;;
esac

if [ $? -eq 0 ]; then
    echo
    echo "================================================"
    echo "✓ Successfully pushed to GitHub!"
    echo "================================================"
    echo
    echo "Repository: https://github.com/ddonovan315/Data-Monitoring"
    echo
else
    echo
    echo "================================================"
    echo "✗ Push failed. Please check your credentials."
    echo "================================================"
    echo
fi
