# GitHub Automation CLI

A production-ready CLI tool for managing multiple GitHub repositories. Batch operations, health monitoring, issue tracking, and automated workflows.

## Features

- **Multi-repo operations**: Clone, push, and sync across 10+ repositories
- **Batch PR creation**: Create pull requests across multiple repositories at once
- **Health dashboard**: Track repository staleness, README status, open issues
- **Cross-repo issue management**: Create, search, and close issues in bulk
- **YAML configuration**: Define repository lists in config files
- **Real GitHub API**: Full integration with GitHub REST API v3

## Installation

```bash
# Install dependencies
pip install -r requirements.txt

# Set your GitHub token
export GITHUB_TOKEN='your_token_here'

# Make CLI executable
chmod +x cli.py
```

Get your GitHub token at: https://github.com/settings/tokens

Required scopes: `repo`, `read:user`, `read:org`

## Quick Start

```bash
# Initialize a config file
./cli.py init-config gh-auto-config.yaml
# Edit the file with your repos

# List your repositories
./cli.py list --user wino65

# Clone multiple repos
./cli.py clone --user wino65 --dest ~/projects

# Check health of all repos
./cli.py health --config gh-auto-config.yaml

# Push all local changes
./cli.py push ~/projects --dry-run  # Preview first
./cli.py push ~/projects            # Actually push

# Create PRs across repos
./cli.py pr --create --title "Update dependencies" --head deps-update --config gh-auto-config.yaml
```

## Configuration File

Create a YAML config file to manage your repositories:

```yaml
# GitHub Automation Config
default_owner: wino65     # Default GitHub username

repositories:
  # Simple format (uses default_owner)
  - repo-name-1
  - repo-name-2
  
  # Full format
  - owner: wino65
    name: my-project
    
  # External repos
  - owner: microsoft
    name: vscode

# Health check settings
health:
  stale_days: 30          # Consider repos stale after 30 days
  readme_days: 90       # Consider README outdated after 90 days

# Auto-sync settings
sync:
  auto_push: false
  sync_readme: true
```

## Commands

### Repository Operations

```bash
# List repositories
./cli.py list --user wino65 --limit 20 --sort updated
./cli.py list --format json  # Output as JSON
./cli.py list --format name  # Just repo names

# Clone repositories
./cli.py clone --user wino65 --dest ~/projects
./cli.py clone --config repos.yaml --branch main

# Check repository status
./cli.py status --local ~/projects
./cli.py status --user wino65

# Push local changes
./cli.py push ~/projects --dry-run
./cli.py push ~/projects/repos/* --branch main
```

### Pull Requests

```bash
# List PRs across repos
./cli.py pr --list --config gh-auto-config.yaml
./cli.py pr --list --state closed

# Create PRs across multiple repos
./cli.py pr --create --title "Bug fix" --head fix-branch --base main --config repos.yaml
./cli.py pr --create --title "Draft PR" --draft --body "Work in progress" --config repos.yaml
```

### Health Dashboard

```bash
# Generate health report (markdown)
./cli.py health --config gh-auto-config.yaml
./cli.py health --user wino65 --stale-days 30 --readme-days 90

# JSON output
./cli.py health --user wino65 --format json

# Save to file
./cli.py health --config repos.yaml --output health-report.md
```

The health report includes:
- Stale repositories (no commits in N days)
- Repositories without README files
- Outdated README files (not updated in N days)
- Open issues summary
- Repository metrics

### Issue Management

```bash
# Show open issues
./cli.py issues --config gh-auto-config.yaml

# Create issue across repos
./cli.py issues --create --title "Update CI config" --labels "chore" --config repos.yaml

# Search for issues
./cli.py issues --search "bug" --config repos.yaml
./cli.py issues --search "TODO" --search-in both

# Issue statistics
./cli.py issues --stats --config repos.yaml

# Close issue
./cli.py issues --close --issue 42 --repo wino65/myrepo

# Generate issue report
./cli.py issues --report --include-closed --output issues.md --config repos.yaml
```

### README Sync

```bash
# Sync README template to all repos
./cli.py sync-readme template.md --local ~/projects
./cli.py sync-readme template.md --config repos.yaml --vars "VERSION=1.0" "YEAR=2026"
```

Template supports variables: `{{REPO_NAME}}`, `{{REPO_PATH}}`, and custom vars.

### Miscellaneous

```bash
# Star repositories
./cli.py star wino65/repo1 wino65/repo2
./cli.py star wino65/repo1 --unstar

# Check API rate limit
./cli.py rate-limit

# Initialize config
./cli.py init-config my-config.yaml
```

## Repository Selection

Most commands accept repositories via:

1. **Config file** (recommended for batch operations):
   ```bash
   ./cli.py health --config gh-auto-config.yaml
   ```

2. **GitHub username** (fetches all repos):
   ```bash
   ./cli.py list --user wino65
   ```

3. **Explicit repo list**:
   ```bash
   ./cli.py issues --repos wino65/repo1 wino65/repo2
   ```

4. **Local path** (scan for git repos):
   ```bash
   ./cli.py status --local ~/projects
   ```

## Python API

You can also use the modules directly in Python:

```python
from gh_manager import GitHubManager
from health_dashboard import HealthDashboard
from issue_tracker import IssueTracker
from sync_repos import RepoSync

# Initialize with token from env
gh = GitHubManager()

# List repos
success, repos = gh.list_user_repos('wino65')

# Get health metrics
health = HealthDashboard(gh)
stale = health.find_stale_repos([('wino65', 'repo1')], days_threshold=30)

# Manage issues
tracker = IssueTracker(gh)
tracker.create_issue('wino65', 'repo1', 'Title', 'Body', labels=['bug'])

# Sync repos
sync = RepoSync(gh)
sync.push_repo('/path/to/repo')
```

## Files

| Module | Purpose |
|--------|---------|
| `cli.py` | Unified command-line interface (argparse) |
| `gh_manager.py` | GitHub API wrapper for multi-repo operations |
| `sync_repos.py` | Clone, push, PR creation, README sync |
| `health_dashboard.py` | Repository health metrics and reports |
| `issue_tracker.py` | Cross-repository issue management |
| `config.py` | Configuration and authentication |

## Health Scoring

The health dashboard calculates:

- **Staleness**: Days since last commit
- **Activity score**: Based on recent commits and issues
- **Documentation health**: README presence and freshness
- **Issue burden**: Open issue count per repo

```python
# Health thresholds (configurable)
stale_days: int = 30    # Days without commit = stale
readme_days: int = 90  # Days since README update = outdated
```

## Error Handling

The CLI provides meaningful error messages:

- Missing `GITHUB_TOKEN` environment variable
- Repository not found (404)
- Rate limiting (shows reset time)
- Authentication failures
- Network errors

## Rate Limiting

GitHub API has rate limits:
- Authenticated: 5,000 requests/hour
- Unauthenticated: 60 requests/hour

Check your status: `./cli.py rate-limit`

The CLI automatically handles pagination for large repo lists.

## License

MIT