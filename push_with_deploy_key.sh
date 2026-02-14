#!/bin/bash

# Push to GitHub using the deploy key

set -e

cd /opt/agents/traffic-monitor

echo "================================================"
echo "Push Traffic Monitor to GitHub (Deploy Key)"
echo "================================================"
echo

# Check if deploy key exists
if [ ! -f ".ssh/deploy_key" ]; then
    echo "❌ Error: Deploy key not found at .ssh/deploy_key"
    echo "Run the key generation script first."
    exit 1
fi

# Check key permissions
if [ "$(stat -c %a .ssh/deploy_key)" != "600" ]; then
    echo "⚠️  Warning: Fixing deploy key permissions..."
    chmod 600 .ssh/deploy_key
fi

# Add github.com to known_hosts if not present
if ! grep -q "github.com" ~/.ssh/known_hosts 2>/dev/null; then
    echo "📝 Adding GitHub to known_hosts..."
    mkdir -p ~/.ssh
    ssh-keyscan github.com >> ~/.ssh/known_hosts 2>/dev/null
fi

# Show git status
echo "📊 Git Status:"
git status --short
echo

# Show what will be pushed
echo "📤 Commits to push:"
git log --oneline origin/main..HEAD 2>/dev/null || git log --oneline -3
echo

# Configure SSH command
export GIT_SSH_COMMAND="ssh -i /opt/agents/traffic-monitor/.ssh/deploy_key -o IdentitiesOnly=yes"

# Set remote to SSH
echo "🔧 Configuring remote..."
git remote set-url origin git@github.com:ddonovan315/Data-Monitoring.git

# Show remote
echo "🌐 Remote repository:"
git remote -v
echo

# Push
echo "🚀 Pushing to GitHub..."
echo

if git push -u origin main; then
    echo
    echo "================================================"
    echo "✅ SUCCESS! Repository pushed to GitHub"
    echo "================================================"
    echo
    echo "View at: https://github.com/ddonovan315/Data-Monitoring"
    echo
    echo "Next steps:"
    echo "1. Visit the repository URL above"
    echo "2. Verify all files are present"
    echo "3. Check README.md displays correctly"
    echo
else
    echo
    echo "================================================"
    echo "❌ PUSH FAILED"
    echo "================================================"
    echo
    echo "Common issues:"
    echo
    echo "1. Deploy key not added to GitHub"
    echo "   → Go to: https://github.com/ddonovan315/Data-Monitoring/settings/keys"
    echo "   → Add the deploy key and check 'Allow write access'"
    echo
    echo "2. Repository doesn't exist"
    echo "   → Make sure https://github.com/ddonovan315/Data-Monitoring exists"
    echo
    echo "3. Permission denied"
    echo "   → Verify the deploy key was added correctly"
    echo "   → Check that 'Allow write access' is enabled"
    echo
    exit 1
fi
