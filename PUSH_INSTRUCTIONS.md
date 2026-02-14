# How to Push to GitHub

## Step 1: Add Deploy Key to GitHub

Copy the public key below and add it to your GitHub repository:

### Public Key:
```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIN8olkvu6xknj8nB5Yp0Aut+HSZWAUvEC4ptoQer1SxB traffic-monitor-deploy-key
```

### Adding the Deploy Key:

1. Go to: https://github.com/ddonovan315/Data-Monitoring/settings/keys

2. Click **"Add deploy key"**

3. Fill in:
   - **Title**: `Traffic Monitor Deploy Key`
   - **Key**: Paste the public key above
   - ✅ **Allow write access** (check this box!)

4. Click **"Add key"**

## Step 2: Push to GitHub

Once the deploy key is added, run:

```bash
cd /opt/agents/traffic-monitor
./push_with_deploy_key.sh
```

Or manually:

```bash
cd /opt/agents/traffic-monitor

# Configure git to use the deploy key
export GIT_SSH_COMMAND="ssh -i /opt/agents/traffic-monitor/.ssh/deploy_key -o IdentitiesOnly=yes"

# Set SSH remote
git remote set-url origin git@github.com:ddonovan315/Data-Monitoring.git

# Push
git push -u origin main
```

## Verification

After pushing, visit:
https://github.com/ddonovan315/Data-Monitoring

You should see:
- ✅ README.md with full documentation
- ✅ All source code
- ✅ 3 commits in history
- ✅ 26 files total

## Troubleshooting

**If you get "Permission denied":**
- Make sure you added the deploy key to GitHub
- Make sure you checked "Allow write access"
- Wait 30 seconds after adding the key for GitHub to propagate

**If you get "Host key verification failed":**
```bash
ssh-keyscan github.com >> ~/.ssh/known_hosts
```

## Security Note

The private key is stored at:
```
/opt/agents/traffic-monitor/.ssh/deploy_key
```

This file is:
- ✅ Excluded from git (.gitignore)
- ✅ Has proper permissions (600)
- ✅ Only works for this specific repository

Never share or commit the private key!
