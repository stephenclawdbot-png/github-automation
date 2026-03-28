#!/usr/bin/env python3
"""Unified CLI interface for GitHub Automation using argparse."""
import os
import sys
import json
import argparse
from pathlib import Path
from typing import Optional, List
from datetime import datetime

# Import our modules
from config import Config
from gh_manager import GitHubManager
from sync_repos import RepoSync
from health_dashboard import HealthDashboard
from issue_tracker import IssueTracker


class GitHubAutomationError(Exception):
    """Custom exception for GitHub Automation CLI errors."""
    pass


def validate_token():
    """Validate that GITHUB_TOKEN is set."""
    try:
        Config.load_from_env()
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def load_repo_config(config_path: str) -> List[tuple]:
    """Load repository list from YAML config file."""
    import yaml
    
    path = Path(config_path).expanduser()
    if not path.exists():
        print(f"Error: Config file not found: {path}", file=sys.stderr)
        return []
    
    try:
        with open(path) as f:
            data = yaml.safe_load(f)
        
        repos = data.get('repositories', [])
        result = []
        default_owner = data.get('default_owner')
        
        for repo in repos:
            if isinstance(repo, str):
                if '/' in repo:
                    parts = repo.split('/')
                    result.append((parts[0], parts[1]))
                elif default_owner:
                    result.append((default_owner, repo))
            elif isinstance(repo, dict):
                owner = repo.get('owner', default_owner)
                name = repo.get('name') or repo.get('repo')
                if owner and name:
                    result.append((owner, name))
        
        return result
    except Exception as e:
        print(f"Error loading config: {e}", file=sys.stderr)
        return []


def get_repo_list(args) -> List[tuple]:
    """Get repo list from args or config."""
    if args.config:
        return load_repo_config(args.config)
    elif args.user:
        # Fetch from GitHub API
        gh = GitHubManager()
        success, repos = gh.list_user_repos(username=args.user)
        if success:
            return [(r['owner']['login'], r['name']) for r in repos if r.get('owner')]
        else:
            print(f"Error fetching repos: {repos}", file=sys.stderr)
            return []
    elif args.repos:
        # Parse from command line
        result = []
        for repo in args.repos:
            if '/' in repo:
                parts = repo.split('/')
                result.append((parts[0], parts[1]))
            else:
                # Assume current user
                gh = GitHubManager()
                success, user = gh.get_authenticated_user()
                if success:
                    result.append((user.get('login'), repo))
        return result
    return []


def print_table(headers: List[str], rows: List[List[str]], min_width: int = 10):
    """Print a formatted table."""
    # Calculate column widths
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(str(cell)), min_width)
    
    # Print header
    header_line = " | ".join(h.ljust(widths[i]) for i, h in enumerate(headers))
    print(header_line)
    print("-" * len(header_line))
    
    # Print rows
    for row in rows:
        print(" | ".join(str(cell).ljust(widths[i]) for i, cell in enumerate(row)))


def print_success(message: str):
    """Print success message."""
    print(f"✅ {message}")


def print_error(message: str):
    """Print error message."""
    print(f"❌ {message}", file=sys.stderr)


def print_warning(message: str):
    """Print warning message."""
    print(f"⚠️  {message}")


def print_info(message: str):
    """Print info message."""
    print(f"ℹ️  {message}")


# ============== SUBCOMMAND HANDLERS ==============


def cmd_list(args):
    """List repositories handler."""
    gh = GitHubManager()
    
    print(f"Fetching repositories for {args.user or 'authenticated user'}...")
    success, repos = gh.list_user_repos(username=args.user, sort=args.sort)
    
    if not success:
        print_error(f"Failed to fetch repos: {repos}")
        sys.exit(1)
    
    if args.limit:
        repos = repos[:args.limit]
    
    if args.format == 'json':
        print(json.dumps(repos, indent=2, default=str))
    elif args.format == 'name':
        for repo in repos:
            print(repo.get('full_name'))
    else:
        # Table format
        headers = ["Repository", "Stars", "Forks", "Issues", "Updated"]
        rows = []
        
        for repo in repos:
            visibility = "🔒" if repo.get('private') else "🌐"
            fork = "🍴" if repo.get('fork') else ""
            name = f"{visibility} {fork} {repo.get('full_name', 'unknown')[:38]}"
            updated = repo.get('updated_at', 'N/A')[:10]
            rows.append([
                name,
                repo.get('stargazers_count', 0),
                repo.get('forks_count', 0),
                repo.get('open_issues_count', 0),
                updated
            ])
        
        print_table(headers, rows)
        print(f"\nTotal: {len(repos)} repositories")


def cmd_clone(args):
    """Clone repositories handler."""
    sync = RepoSync()
    repos = get_repo_list(args)
    
    if not repos:
        print_error("No repositories specified. Use --repos, --user, or --config")
        sys.exit(1)
    
    print(f"Cloning {len(repos)} repositories to {args.dest}...")
    
    results = sync.batch_clone_repos(
        repos,
        base_dest=args.dest,
        branch=args.branch
    )
    
    if results["cloned"]:
        print_success(f"Cloned {len(results['cloned'])} repositories:")
        for r in results["cloned"]:
            print(f"  - {r['repo']} → {r['path']}")
    
    if results["failed"]:
        print_error(f"Failed to clone {len(results['failed'])} repositories:")
        for r in results["failed"]:
            print(f"  - {r['repo']}: {r['error']}")
    
    if results["skipped"]:
        print_warning(f"Skipped {len(results['skipped'])} repositories:")
        for r in results["skipped"]:
            print(f"  - {r['repo']}: {r['reason']}")


def cmd_status(args):
    """Repository status handler."""
    sync = RepoSync()
    gh = GitHubManager()
    
    if args.local:
        # Check local repos
        print(f"Scanning {args.local} for repositories...")
        local_repos = sync.find_local_repos(args.local, max_depth=args.depth)
        
        headers = ["Repository", "Branch", "Unpushed", "Uncommitted", "Status"]
        rows = []
        
        for repo in local_repos:
            if repo["is_github"]:
                if repo["unpushed_count"] > 0:
                    status = "⬆️  Push needed"
                elif repo["has_uncommitted"]:
                    status = "📝 Uncommitted"
                else:
                    status = "✅ Synced"
            else:
                status = "⚠️  No remote"
            
            rows.append([
                repo["name"],
                repo["current_branch"],
                repo["unpushed_count"],
                "Yes" if repo["has_uncommitted"] else "No",
                status
            ])
        
        print_table(headers, rows)
        print(f"\nTotal: {len(local_repos)} repositories found")
    
    elif args.repos or args.config or args.user:
        repos = get_repo_list(args)
        
        print(f"Checking status of {len(repos)} repositories...")
        
        headers = ["Repository", "Stars", "Forks", "Language", "Updated"]
        rows = []
        
        for owner, repo in repos:
            success, metadata = gh.get_repo_metadata(owner, repo)
            if success:
                updated = metadata.get("pushed_at", "N/A")[:10]
                rows.append([
                    f"{owner}/{repo}",
                    metadata.get("stars", 0),
                    metadata.get("forks", 0),
                    metadata.get("language") or "N/A",
                    updated
                ])
            else:
                rows.append([f"{owner}/{repo}", "-", "-", "Error", "-"])
        
        print_table(headers, rows)
    else:
        print_error("Specify --local PATH or provide repos via --repos/--config/--user")
        sys.exit(1)


def cmd_push(args):
    """Push repositories handler."""
    sync = RepoSync()
    
    repo_paths = []
    for path in args.paths:
        p = Path(path).expanduser().resolve()
        if p.is_dir():
            # Check if it's a repo
            if (p / ".git").exists():
                repo_paths.append(str(p))
            else:
                # Find repos inside
                found = sync.find_local_repos(str(p), max_depth=args.depth or 2)
                repo_paths.extend([r["path"] for r in found])
        else:
            repo_paths.append(path)
    
    if args.dry_run:
        print("Dry run - no changes will be made")
    
    pushed = 0
    failed = 0
    skipped = 0
    
    for path in repo_paths:
        info = sync._get_local_repo_info(Path(path))
        
        if not info:
            print_error(f"{path}: Not a valid git repository")
            failed += 1
            continue
        
        if not info["is_github"]:
            print_warning(f"{info['name']}: No GitHub remote configured")
            skipped += 1
            continue
        
        if info["unpushed_count"] == 0:
            print_info(f"{info['name']}: Already up to date")
            skipped += 1
            continue
        
        if args.dry_run:
            print(f"Would push {info['name']} ({info['unpushed_count']} commits)")
            continue
        
        branch = args.branch or info["current_branch"]
        success, message = sync.push_repo(path, branch, set_upstream=True)
        
        if success:
            print_success(f"{info['name']}: {message}")
            pushed += 1
        else:
            print_error(f"{info['name']}: {message}")
            failed += 1
    
    print(f"\n{'='*50}")
    print(f"Pushed: {pushed}, Failed: {failed}, Skipped: {skipped}")
    
    if failed > 0:
        sys.exit(1)


def cmd_pr(args):
    """Pull request handler."""
    sync = RepoSync()
    repos = get_repo_list(args)
    
    if not repos:
        print_error("No repositories specified")
        sys.exit(1)
    
    if args.list:
        # List PRs
        headers = ["Repository", "PR #", "Title", "State", "Branch"]
        rows = []
        
        for owner, repo in repos:
            success, prs = sync.list_pull_requests(owner, repo, state=args.state)
            if success:
                for pr in prs[:10]:  # Limit to 10 per repo
                    rows.append([
                        f"{owner}/{repo}",
                        f"#{pr.get('number')}",
                        pr.get('title', '')[:40],
                        pr.get('state'),
                        pr.get('head', {}).get('ref', '')[:20]
                    ])
        
        print_table(headers, rows)
    elif args.create:
        # Create PRs
        print(f"Creating PRs in {len(repos)} repositories...")
        
        results = sync.batch_create_pull_requests(
            repos,
            title=args.title or f"Update from {args.head}",
            head_branch=args.head or "feature-branch",
            base_branch=args.base or "main",
            body=args.body or "Automated pull request",
            draft=args.draft
        )
        
        if results["created"]:
            print_success(f"Created {len(results['created'])} PRs:")
            for r in results["created"]:
                print(f"  - {r['repo']} #{r['pr_number']}: {r.get('title', '')}")
                print(f"    {r['url']}")
        
        if results["failed"]:
            print_error(f"Failed to create {len(results['failed'])} PRs")
            for r in results["failed"]:
                print(f"  - {r['repo']}: {r['error']}")


def cmd_health(args):
    """Health dashboard handler."""
    health = HealthDashboard()
    gh = GitHubManager()
    
    repos = get_repo_list(args)
    
    if not repos:
        # Get all user repos
        print("Fetching repositories...")
        success, repo_data = gh.list_user_repos(args.user)
        if success:
            repos = [(r['owner']['login'], r['name']) for r in repo_data if r.get('owner')]
        else:
            print_error(f"Failed to fetch repos: {repo_data}")
            sys.exit(1)
    
    print(f"Analyzing {len(repos)} repositories...")
    
    if args.format == 'json':
        stale = health.find_stale_repos(repos, args.stale_days)
        no_readme = health.find_repos_without_readme(repos)
        outdated = health.find_outdated_readmes(repos, args.readme_days)
        issues = health.aggregate_open_issues(repos)
        
        data = {
            "generated_at": datetime.now().isoformat(),
            "stale_repos": stale,
            "no_readme": no_readme,
            "outdated_readmes": outdated,
            "open_issues": issues
        }
        
        if args.output:
            with open(args.output, 'w') as f:
                json.dump(data, f, indent=2, default=str)
            print_success(f"Report saved to {args.output}")
        else:
            print(json.dumps(data, indent=2, default=str))
    else:
        report = health.generate_health_report(
            username=args.user,
            stale_days=args.stale_days,
            readme_days=args.readme_days
        )
        
        if args.output:
            with open(args.output, 'w') as f:
                f.write(report)
            print_success(f"Report saved to {args.output}")
        else:
            print(report)


def cmd_issues(args):
    """Issue management handler."""
    tracker = IssueTracker()
    repos = get_repo_list(args)
    
    if args.report:
        print(f"Generating issue report for {len(repos)} repositories...")
        report = tracker.generate_issue_report(repos, include_closed=args.include_closed)
        
        if args.output:
            with open(args.output, 'w') as f:
                f.write(report)
            print_success(f"Report saved to {args.output}")
        else:
            print(report)
    
    elif args.search:
        print(f"Searching for issues matching '{args.search}'...")
        matches = tracker.find_issues_by_pattern(repos, args.search, search_in=args.search_in)
        
        if args.format == 'json':
            print(json.dumps(matches, indent=2, default=str))
        else:
            headers = ["Repository", "#", "Title", "State", "Created"]
            rows = []
            for m in matches[:50]:  # Limit output
                rows.append([
                    m['repo'],
                    f"#{m['number']}",
                    m['title'][:40],
                    m['state'],
                    m['created_at'][:10] if m['created_at'] else "N/A"
                ])
            print_table(headers, rows)
            print(f"\nFound {len(matches)} matching issues")
    
    elif args.stats:
        print(f"Fetching issue statistics for {len(repos)} repositories...")
        stats = tracker.get_issue_statistics(repos)
        
        print(f"\n{'='*40}")
        print("ISSUE STATISTICS")
        print(f"{'='*40}")
        print(f"Total Open Issues: {stats['total_open']}")
        print(f"Total Closed Issues: {stats['total_closed']}")
        print(f"Unassigned Issues: {stats['unassigned']}")
        
        if stats['by_labels']:
            print(f"\nTop Labels:")
            for label, count in sorted(stats['by_labels'].items(), key=lambda x: -x[1])[:10]:
                print(f"  - {label}: {count}")
    
    elif args.create:
        if not repos:
            print_error("No repositories specified")
            sys.exit(1)
        
        print(f"Creating issue '{args.title}' in {len(repos)} repositories...")
        results = tracker.batch_create_issues(
            repos,
            title=args.title,
            body=args.body,
            labels=args.labels.split(',') if args.labels else None
        )
        
        if results["successful"]:
            print_success(f"Created {len(results['successful'])} issues:")
            for r in results["successful"]:
                print(f"  - {r['repo']} #{r['issue_number']}")
        
        if results["failed"]:
            print_error(f"Failed {len(results['failed'])}")
        
        if results["skipped"]:
            print_warning(f"Skipped {len(results['skipped'])} (duplicates)")
    
    elif args.close:
        # Close specific issue
        if not args.issue:
            print_error("Specify --issue number to close")
            sys.exit(1)
        
        if len(repos) != 1:
            print_error("--close requires exactly one repository")
            sys.exit(1)
        
        owner, repo = repos[0]
        success, data = tracker.close_issue(owner, repo, args.issue, comment=args.comment)
        
        if success:
            print_success(f"Closed issue #{args.issue} in {owner}/{repo}")
        else:
            print_error(f"Failed to close issue: {data}")
    
    else:
        # Default: show open issues
        if not repos:
            print_error("No repositories specified")
            sys.exit(1)
        
        all_issues = []
        for owner, repo in repos:
            success, issues = tracker.list_repo_issues(owner, repo, state="open")
            if success:
                for issue in issues[:5]:  # Limit per repo
                    all_issues.append({
                        'repo': f"{owner}/{repo}",
                        'number': issue.get('number'),
                        'title': issue.get('title'),
                        'created_at': issue.get('created_at', '')[:10],
                        'comments': issue.get('comments', 0)
                    })
        
        headers = ["Repository", "#", "Title", "Created", "Comments"]
        rows = [[i['repo'], f"#{i['number']}", i['title'][:35], i['created_at'], i['comments']] 
                for i in all_issues]
        
        print_table(headers, rows)
        print(f"\nShowing first 5 issues per repository")


def cmd_sync_readme(args):
    """Sync README across repos handler."""
    sync = RepoSync()
    
    template = Path(args.template).expanduser()
    if not template.exists():
        print_error(f"Template not found: {template}")
        sys.exit(1)
    
    # Determine target repos
    if args.local:
        targets = [r["path"] for r in sync.find_local_repos(args.local, max_depth=3)]
    elif args.config:
        repos = load_repo_config(args.config)
        targets = [f"./{r[1]}" for r in repos]  # Assume relative paths
    else:
        print_error("Specify --local or --config for target repos")
        sys.exit(1)
    
    variables = {}
    if args.vars:
        for var in args.vars:
            if '=' in var:
                key, value = var.split('=', 1)
                variables[key] = value
    
    results = sync.sync_readme_template(str(template), targets, variables)
    
    if results["updated"]:
        print_success(f"Updated {len(results['updated'])} README files")
        for path in results["updated"]:
            print(f"  - {path}")
    
    if results["unchanged"]:
        print_info(f"Skipped {len(results['unchanged'])} (unchanged)")
    
    if results["failed"]:
        print_error(f"Failed {len(results['failed'])}")


def cmd_star(args):
    """Star/unstar handler."""
    gh = GitHubManager()
    
    parsed_repos = []
    for repo in args.repos:
        if '/' in repo:
            parts = repo.split('/')
            parsed_repos.append((parts[0], parts[1]))
        else:
            # Get current user
            success, user = gh.get_authenticated_user()
            if success:
                parsed_repos.append((user.get('login'), repo))
    
    action = "Unstarring" if args.unstar else "Starring"
    print(f"{action} {len(parsed_repos)} repositories...")
    
    if args.unstar:
        results = gh.batch_unstar_repos(parsed_repos)
    else:
        results = gh.batch_star_repos(parsed_repos)
    
    for repo in results["successful"]:
        print_success(f"{action.rstrip('ing')}ed: {repo}")
    
    for repo in results["failed"]:
        print_error(f"Failed: {repo}")
    
    if results["failed"]:
        sys.exit(1)


def cmd_rate_limit(args):
    """Check rate limit handler."""
    gh = GitHubManager()
    
    success, data = gh.get_rate_limit()
    
    if success:
        core = data.get('resources', {}).get('core', {})
        limit = core.get('limit', 0)
        remaining = core.get('remaining', 0)
        reset_time = core.get('reset', 0)
        
        reset_dt = datetime.fromtimestamp(reset_time)
        usage_pct = ((limit - remaining) / limit) * 100 if limit > 0 else 0
        
        print(f"\nGitHub API Rate Limit")
        print("=" * 25)
        print(f"Limit:    {limit}")
        print(f"Remaining: {remaining}")
        print(f"Used:      {limit - remaining} ({usage_pct:.1f}%)")
        print(f"Resets at: {reset_dt.strftime('%Y-%m-%d %H:%M:%S')}")
    else:
        print_error(f"Failed to get rate limit: {data}")


def cmd_init_config(args):
    """Initialize a sample config file."""
    sample = """# GitHub Automation Config
# Set your default GitHub username
default_owner: yourusername

# List of repositories to manage
repositories:
  # Simple format (uses default_owner)
  - repo-name-1
  - repo-name-2
  
  # Full format
  - owner: yourusername
    name: another-repo
  
  # External repos
  - owner: microsoft
    name: vscode
  - owner: torvalds
    name: linux

# Health check settings
health:
  stale_days: 30
  readme_days: 90

# Auto-sync settings
sync:
  auto_push: false
  sync_readme: true
"""
    
    config_path = Path(args.path).expanduser()
    
    if config_path.exists() and not args.force:
        print_error(f"Config already exists: {config_path}")
        print("Use --force to overwrite")
        sys.exit(1)
    
    config_path.parent.mkdir(parents=True, exist_ok=True)
    with open(config_path, 'w') as f:
        f.write(sample)
    
    print_success(f"Created config file: {config_path}")
    print("\nEdit the file and set:")
    print("  1. Your GitHub username as default_owner")
    print("  2. Add your repositories to the list")
    print("\nThen run: gh-auto --config your-config.yaml <command>")


def create_parser():
    """Create and configure argument parser."""
    parser = argparse.ArgumentParser(
        prog='gh-auto',
        description='GitHub Automation CLI - Manage multiple repositories',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Environment Variables:
  GITHUB_TOKEN    Required. Your GitHub personal access token

Examples:
  gh-auto list --user wino65
  gh-auto clone --user wino65 --dest ~/projects
  gh-auto health --config repos.yaml
  gh-auto issues --search "bug" --config repos.yaml
  gh-auto push ~/projects --dry-run
  gh-auto pr --create --title "Fix bug" --head fix-branch --config repos.yaml
        """
    )
    
    parser.add_argument('--version', action='version', version='%(prog)s 1.0.0')
    parser.add_argument('-v', '--verbose', action='store_true', help='Verbose output')
    
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # ============== LIST COMMAND ==============
    list_parser = subparsers.add_parser('list', help='List repositories')
    list_parser.add_argument('-u', '--user', help='GitHub username (default: authenticated user)')
    list_parser.add_argument('-l', '--limit', type=int, help='Limit number of repos')
    list_parser.add_argument('-s', '--sort', default='updated', 
                             choices=['created', 'updated', 'pushed', 'full_name'],
                             help='Sort order')
    list_parser.add_argument('-f', '--format', default='table',
                             choices=['table', 'json', 'name'],
                             help='Output format')
    list_parser.set_defaults(func=cmd_list)
    
    # ============== CLONE COMMAND ==============
    clone_parser = subparsers.add_parser('clone', help='Clone repositories')
    clone_parser.add_argument('--dest', default='.', help='Destination directory')
    clone_parser.add_argument('-b', '--branch', help='Branch to checkout')
    add_repo_selection_args(clone_parser)
    clone_parser.set_defaults(func=cmd_clone)
    
    # ============== STATUS COMMAND ==============
    status_parser = subparsers.add_parser('status', help='Show repository status')
    status_parser.add_argument('--local', help='Check local repos at path')
    status_parser.add_argument('-d', '--depth', type=int, default=3, help='Search depth')
    add_repo_selection_args(status_parser)
    status_parser.set_defaults(func=cmd_status)
    
    # ============== PUSH COMMAND ==============
    push_parser = subparsers.add_parser('push', help='Push repositories')
    push_parser.add_argument('paths', nargs='+', help='Paths to repositories')
    push_parser.add_argument('-b', '--branch', help='Branch to push')
    push_parser.add_argument('-d', '--depth', type=int, help='Search depth for directories')
    push_parser.add_argument('--dry-run', action='store_true', help='Show what would be pushed')
    push_parser.set_defaults(func=cmd_push)
    
    # ============== PR COMMAND ==============
    pr_parser = subparsers.add_parser('pr', help='Manage pull requests')
    pr_parser.add_argument('--list', action='store_true', help='List PRs')
    pr_parser.add_argument('--create', action='store_true', help='Create PRs')
    pr_parser.add_argument('-t', '--title', help='PR title')
    pr_parser.add_argument('--head', help='Head branch')
    pr_parser.add_argument('--base', default='main', help='Base branch')
    pr_parser.add_argument('--body', help='PR description')
    pr_parser.add_argument('--draft', action='store_true', help='Create as draft')
    pr_parser.add_argument('-s', '--state', default='open',
                           choices=['open', 'closed', 'all'],
                           help='PR state filter')
    add_repo_selection_args(pr_parser)
    pr_parser.set_defaults(func=cmd_pr)
    
    # ============== HEALTH COMMAND ==============
    health_parser = subparsers.add_parser('health', help='Repository health dashboard')
    health_parser.add_argument('--stale-days', type=int, default=30,
                                help='Days to consider stale')
    health_parser.add_argument('--readme-days', type=int, default=90,
                                help='Days to consider README outdated')
    health_parser.add_argument('-o', '--output', help='Save report to file')
    health_parser.add_argument('-f', '--format', default='markdown',
                               choices=['markdown', 'json'],
                               help='Report format')
    add_repo_selection_args(health_parser)
    health_parser.set_defaults(func=cmd_health)
    
    # ============== ISSUES COMMAND ==============
    issues_parser = subparsers.add_parser('issues', help='Issue management')
    issues_parser.add_argument('--report', action='store_true', help='Generate issue report')
    issues_parser.add_argument('--stats', action='store_true', help='Show statistics')
    issues_parser.add_argument('--search', help='Search for issues matching pattern')
    issues_parser.add_argument('--search-in', default='title',
                               choices=['title', 'body', 'both'],
                               help='Search in title/body/both')
    issues_parser.add_argument('--create', action='store_true', help='Create issue')
    issues_parser.add_argument('--close', action='store_true', help='Close issue')
    issues_parser.add_argument('-t', '--title', help='Issue title')
    issues_parser.add_argument('--body', help='Issue body')
    issues_parser.add_argument('--labels', help='Comma-separated label names')
    issues_parser.add_argument('--issue', type=int, help='Issue number')
    issues_parser.add_argument('--comment', help='Comment when closing')
    issues_parser.add_argument('--include-closed', action='store_true',
                                help='Include closed in report')
    issues_parser.add_argument('-o', '--output', help='Save report to file')
    issues_parser.add_argument('-f', '--format', default='table',
                               choices=['table', 'json'],
                               help='Output format')
    add_repo_selection_args(issues_parser)
    issues_parser.set_defaults(func=cmd_issues)
    
    # ============== SYNC-README COMMAND ==============
    readme_parser = subparsers.add_parser('sync-readme', help='Sync README across repos')
    readme_parser.add_argument('template', help='README template file')
    readme_parser.add_argument('--local', help='Local repos base path')
    readme_parser.add_argument('--vars', nargs='+', help='Template variables (KEY=value)')
    add_repo_selection_args(readme_parser)
    readme_parser.set_defaults(func=cmd_sync_readme)
    
    # ============== STAR COMMAND ==============
    star_parser = subparsers.add_parser('star', help='Star/unstar repositories')
    star_parser.add_argument('repos', nargs='+', help='Repositories to star')
    star_parser.add_argument('--unstar', action='store_true', help='Unstar instead')
    star_parser.set_defaults(func=cmd_star)
    
    # ============== RATE-LIMIT COMMAND ==============
    limit_parser = subparsers.add_parser('rate-limit', help='Check API rate limit')
    limit_parser.set_defaults(func=cmd_rate_limit)
    
    # ============== INIT-CONFIG COMMAND ==============
    init_parser = subparsers.add_parser('init-config', help='Create sample config')
    init_parser.add_argument('path', nargs='?', default='gh-auto-config.yaml',
                              help='Config file path')
    init_parser.add_argument('--force', action='store_true', help='Overwrite existing')
    init_parser.set_defaults(func=cmd_init_config)
    
    return parser


def add_repo_selection_args(parser):
    """Add standard arguments for repo selection."""
    group = parser.add_argument_group('Repository Selection')
    group.add_argument('-c', '--config', help='YAML config file with repo list')
    group.add_argument('-u', '--user', help='GitHub username (fetch all repos)')
    group.add_argument('-r', '--repos', nargs='+', help='Specific repos (owner/repo)')


def main():
    """Main entry point."""
    parser = create_parser()
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    # Validate token before running commands (except init-config)
    if args.command != 'init-config':
        validate_token()
    
    # Run the command
    args.func(args)


if __name__ == '__main__':
    main()