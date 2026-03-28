# GitHub Automation CLI v1.0

A powerful command-line tool for managing 10+ GitHub repositories with real GitHub API integration.

## Features

- 📋 **List Repositories** - View all repos with metadata, pagination support for 100+
- 🔄 **Sync Repositories** - Detect and push local repos to GitHub
- 📊 **Health Dashboard** - Aggregate metrics, find stale repos, generate reports
- 🐛 **Issue Tracking** - View open issues across all repositories
- ⭐ **Batch Operations** - Star/unstar multiple repos at once
- 🚀 **Push All** - Batch push multiple local repositories

## Installation

```bash
# Clone and navigate to the project
cd github-automation

# Install dependencies
pip install -r requirements.txt

# Set up your GitHub token
export GITHUB_TOKEN='your_github_token_here'
```

### Getting a GitHub Token

1. Go to GitHub Settings → Developer settings → Personal access tokens → Tokens (classic)
2. Click "Generate new token (classic)"
3. Select scopes: `repo`, `read:user`, `user:email`
4. Copy the token and set it as `GITHUB_TOKEN`

## Usage

### List Repositories

```bash
# List all repos for the authenticated user
python cli.py list

# List repos for a specific user
python cli.py list --user octocat

# List with JSON output
python cli.py list --output json

# Show only names
python cli.py list --output name

# Limit to top 10
python cli.py list --limit 10
```

### Sync Repositories

```bash
# Scan a directory for local git repos
python cli.py sync ~/projects

# Specify search depth
python cli.py sync ~/projects --depth 2

# Dry run (show what would happen)
python cli.py sync ~/projects --dry-run

# Output as JSON
python cli.py sync ~/projects --output json
```

### Health Dashboard

```bash
# Generate health report
python cli.py health

# Check for repos stale more than 60 days
python cli.py health --stale-days 60

# Save report to file
python cli.py health --output report.md

# JSON format for programmatic use
python cli.py health --format json --output report.json
```

### Issue Tracking

```bash
# Show open issues across all repos
python cli.py issues

# For a specific user
python cli.py issues --user octocat

# Include closed issues
python cli.py issues --state all
```

### Push Multiple Repositories

```bash
# Push specific repos
python cli.py push-all ./my-project ./another-project

# Push with custom branch
python cli.py push-all ./my-project --branch develop

# Push all repos in a directory
python cli.py push-all ~/projects/

# Dry run
python cli.py push-all ~/projects/ --dry-run
```

### Batch Star/Unstar

```bash
# Star repositories
python cli.py star owner/repo1 owner/repo2

# Star multiple at once
python cli.py star facebook/react vuejs/vue angular/angular

# Unstar repositories
python cli.py star owner/repo --unstar
```

### Check Rate Limit

```bash
# View remaining API quota
python cli.py rate-limit
```

## File Structure

```
github-automation/
├── cli.py                 # Main entry point - unified CLI
├── gh_manager.py          # GitHub API wrapper (core operations)
├── sync_repos.py          # Repository synchronization logic
├── health_dashboard.py    # Metrics aggregation and reports
├── config.py              # Settings and authentication
├── requirements.txt       # Python dependencies
└── README.md              # This file
```

## Python API

You can also use the modules directly in your Python code:

```python
from gh_manager import GitHubManager
from health_dashboard import HealthDashboard

# Initialize manager
gh = GitHubManager()

# List all repos
success, repos = gh.list_user_repos()
for repo in repos:
    print(f"{repo['full_name']}: ⭐ {repo['stargazers_count']}")

# Generate health report
health = HealthDashboard(gh)
report = health.generate_health_report()
print(report)
```

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `GITHUB_TOKEN` | Yes | GitHub personal access token |

## Error Handling

The CLI provides clear error messages:
- Missing token → Instructions on how to set it
- API errors → HTTP status and message
- Network errors → Connection details

## Rate Limiting

GitHub API has rate limits:
- **Authenticated**: 5,000 requests/hour
- **Unauthenticated**: 60 requests/hour

Use `python cli.py rate-limit` to check your current quota.

## Examples

### Daily Workflow

```bash
# Check status of all local projects
python cli.py sync ~/projects

# Generate health report for your GitHub account
python cli.py health --output ~/reports/daily-health.md

# Push any pending changes
python cli.py push-all ~/projects/
```

### Repository Audit

```bash
# Find stale repositories (no commits in 90 days)
python cli.py health --stale-days 90 --output audit.md

# Find repos missing README
python cli.py health --format json | jq '.no_readme'
```

## License

MIT License - feel free to use and modify.

## Troubleshooting

### Token Issues
If you see "GITHUB_TOKEN environment variable is required", make sure:
1. The token is set: `echo $GITHUB_TOKEN`
2. It's exported in your shell: `export GITHUB_TOKEN=...`
3. The token has the required scopes

### SSH vs HTTPS
For pushing repos, ensure you have SSH keys set up:
```bash
ssh -T git@github.com
```

Or use HTTPS with a credential helper.

## Contributing

This is a standalone CLI tool. Extend it by:
- Adding new commands to `cli.py`
- Extending `GitHubManager` for new API endpoints
- Enhancing `HealthDashboard` with new metrics
