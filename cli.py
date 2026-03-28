"""Unified CLI interface for GitHub Automation."""
import os
import sys
import json
from pathlib import Path
from typing import Optional

import click

from config import Config
from gh_manager import GitHubManager
from sync_repos import RepoSync
from health_dashboard import HealthDashboard


# Custom exception handler
class GitHubAutomationError(Exception):
    """Custom exception for GitHub Automation CLI errors."""
    pass


def validate_token():
    """Validate that GITHUB_TOKEN is set."""
    try:
        Config.load_from_env()
    except ValueError as e:
        click.echo(click.style(f"Error: {e}", fg="red", bold=True))
        sys.exit(1)


@click.group()
@click.version_option(version="1.0.0", prog_name="gh-automation")
@click.pass_context
def cli(ctx):
    """GitHub Automation CLI - Manage multiple repositories with ease."""
    # Ensure context object exists
    ctx.ensure_object(dict)
    
    # Validate token on startup
    validate_token()
    
    # Initialize shared objects
    ctx.obj['gh'] = GitHubManager()
    ctx.obj['sync'] = RepoSync()
    ctx.obj['health'] = HealthDashboard()


@cli.command()
@click.option('--user', '-u', help='GitHub username (default: authenticated user)')
@click.option('--limit', '-l', default=None, type=int, help='Limit number of repos to show')
@click.option('--sort', '-s', default='updated', 
              type=click.Choice(['updated', 'created', 'pushed', 'full_name']),
              help='Sort order')
@click.option('--output', '-o', type=click.Choice(['table', 'json', 'name']), 
              default='table', help='Output format')
@click.pass_context
def list(ctx, user, limit, sort, output):
    """List all repositories for a user."""
    gh = ctx.obj['gh']
    
    with click.progressbar(length=100, label='Fetching repositories') as bar:
        success, repos = gh.list_user_repos(username=user, sort=sort)
        bar.update(100)
    
    if not success:
        click.echo(click.style(f"Error: {repos}", fg="red"), err=True)
        sys.exit(1)
    
    if limit:
        repos = repos[:limit]
    
    if output == 'json':
        click.echo(json.dumps(repos, indent=2, default=str))
    elif output == 'name':
        for repo in repos:
            click.echo(repo.get('full_name'))
    else:
        # Table output
        click.echo(f"\n{'Repository':<40} {'Stars':<8} {'Forks':<8} {'Issues':<8} {'Updated':<20}")
        click.echo("=" * 85)
        
        for repo in repos:
            name = repo.get('full_name', 'unknown')[:38]
            stars = repo.get('stargazers_count', 0)
            forks = repo.get('forks_count', 0)
            issues = repo.get('open_issues_count', 0)
            updated = repo.get('updated_at', 'N/A')[:19]
            
            visibility = "🔒" if repo.get('private') else "🌐"
            fork_indicator = "🍴" if repo.get('fork') else "  "
            
            click.echo(f"{visibility} {fork_indicator} {name:<36} {stars:<8} {forks:<8} {issues:<8} {updated}")
        
        click.echo(f"\nTotal: {len(repos)} repositories")


@cli.command()
@click.argument('path', default='.')
@click.option('--depth', '-d', default=3, help='Maximum directory depth to search')
@click.option('--dry-run', is_flag=True, help='Show what would be done without making changes')
@click.option('--output', '-o', type=click.Choice(['table', 'json']), default='table')
@click.pass_context
def sync(ctx, path, depth, dry_run, output):
    """Detect and sync local repositories with GitHub."""
    sync = ctx.obj['sync']
    
    base_path = Path(path).expanduser().resolve()
    if not base_path.exists():
        click.echo(click.style(f"Path not found: {base_path}", fg="red"), err=True)
        sys.exit(1)
    
    click.echo(f"Scanning for repositories in {base_path}...")
    
    local_repos = sync.find_local_repos(str(base_path), max_depth=depth)
    
    # Filter to unpushed repos
    unpushed = sync.detect_unpushed_repos(str(base_path), max_depth=depth)
    
    if output == 'json':
        click.echo(json.dumps({
            "total_local": len(local_repos),
            "unpushed": unpushed
        }, indent=2, default=str))
    else:
        click.echo(f"\n{'Local Repositories':<50} {'Status':<20}")
        click.echo("=" * 70)
        
        for repo in local_repos:
            status = "✅ Up to date"
            if repo.get('unpushed_count', 0) > 0:
                status = f"⬆️ {repo['unpushed_count']} unpushed"
            elif not repo.get('is_github'):
                status = "⚠️ No remote"
            elif repo.get('has_uncommitted'):
                status = "📝 Uncommitted changes"
            
            click.echo(f"{repo['name']:<50} {status}")
        
        click.echo(f"\nTotal: {len(local_repos)} repos, {len(unpushed)} need attention")
        
        if unpushed and dry_run:
            click.echo("\n(Dry run - no changes made)")


@cli.command()
@click.option('--user', '-u', help='GitHub username (default: authenticated user)')
@click.option('--stale-days', '-s', default=30, help='Days to consider a repo stale')
@click.option('--readme-days', '-r', default=90, help='Days to consider README outdated')
@click.option('--output', '-o', 'output_path', help='Save report to file')
@click.option('--format', '-f', 'report_format', 
              type=click.Choice(['markdown', 'json']),
              default='markdown', help='Report format')
@click.pass_context
def health(ctx, user, stale_days, readme_days, output_path, report_format):
    """Generate repository health dashboard."""
    health = ctx.obj['health']
    
    click.echo("Generating health report...")
    
    if report_format == 'json':
        # Get raw data for JSON output
        success, repos = health.gh.list_user_repos(user)
        if success:
            repo_list = [(r['owner']['login'], r['name']) for r in repos if r.get('owner')]
            data = {
                "stale_repos": health.find_stale_repos(repo_list, stale_days),
                "no_readme": health.find_repos_without_readme(repo_list),
                "outdated_readmes": health.find_outdated_readmes(repo_list, readme_days),
                "open_issues": health.aggregate_open_issues(repo_list)
            }
            report = json.dumps(data, indent=2, default=str)
        else:
            click.echo(click.style(f"Error: {repos}", fg="red"), err=True)
            sys.exit(1)
    else:
        report = health.generate_health_report(user, stale_days, readme_days)
    
    if output_path:
        if health.save_report(report, output_path):
            click.echo(click.style(f"✅ Report saved to {output_path}", fg="green"))
        else:
            click.echo(click.style(f"❌ Failed to save report", fg="red"), err=True)
            sys.exit(1)
    else:
        click.echo("\n" + report)


@cli.command()
@click.option('--user', '-u', help='GitHub username (default: authenticated user)')
@click.option('--state', '-s', default='open', 
              type=click.Choice(['open', 'closed', 'all']),
              help='Issue state filter')
@click.option('--output', '-o', type=click.Choice(['table', 'json']), default='table')
@click.pass_context
def issues(ctx, user, state, output):
    """Show open issues across all repositories."""
    gh = ctx.obj['gh']
    health = ctx.obj['health']
    
    click.echo("Fetching repositories...")
    success, repos = gh.list_user_repos(user)
    
    if not success:
        click.echo(click.style(f"Error: {repos}", fg="red"), err=True)
        sys.exit(1)
    
    repo_list = [(r['owner']['login'], r['name']) for r in repos if r.get('owner')]
    
    # Just show aggregate for now
    if output == 'json':
        issues_data = health.aggregate_open_issues(repo_list)
        click.echo(json.dumps(issues_data, indent=2, default=str))
    else:
        click.echo(f"Found {len(repo_list)} repositories. Analyzing issues...")
        issues_data = health.aggregate_open_issues(repo_list)
        
        click.echo(f"\n{'Metric':<30} {'Count':<10}")
        click.echo("=" * 40)
        click.echo(f"{'Total Open Issues':<30} {issues_data['total_issues']:<10}")
        click.echo(f"{'Repos with Issues':<30} {issues_data['repos_with_issues']:<10}")
        click.echo(f"{'Clean Repos':<30} {issues_data['repos_without_issues']:<10}")
        
        if issues_data.get('errors'):
            click.echo(f"\n⚠️ Errors fetching {len(issues_data['errors'])} repositories")


@cli.command()
@click.argument('paths', nargs=-1, required=True)
@click.option('--branch', '-b', help='Branch to push (default: current branch)')
@click.option('--setup-remote', is_flag=True, help='Auto-setup remote if missing')
@click.option('--dry-run', is_flag=True, help='Show what would be pushed')
@click.pass_context
def push_all(ctx, paths, branch, setup_remote, dry_run):
    """Push multiple local repositories to GitHub."""
    sync = ctx.obj['sync']
    
    results = {"pushed": [], "failed": [], "skipped": []}
    
    for path in paths:
        expanded_path = Path(path).expanduser().resolve()
        
        if not expanded_path.exists():
            results["failed"].append({"path": path, "reason": "Path does not exist"})
            continue
        
        if expanded_path.is_dir():
            # Check if it's a git repo
            git_dir = expanded_path / ".git"
            if git_dir.exists():
                path_list = [str(expanded_path)]
            else:
                # Search for repos in this directory
                path_list = [r["path"] for r in sync.find_local_repos(str(expanded_path))]
        else:
            path_list = [str(expanded_path)]
        
        for repo_path in path_list:
            repo_info = sync._get_local_repo_info(Path(repo_path))
            
            if not repo_info:
                results["failed"].append({"path": repo_path, "reason": "Not a git repository"})
                continue
            
            if dry_run:
                click.echo(f"Would push: {repo_info['name']} ({repo_info.get('unpushed_count', 0)} commits)")
                continue
            
            # Handle remote setup
            if setup_remote and not repo_info.get('is_github'):
                click.echo(f"Setting up remote for {repo_info['name']}...")
                # Note: This would need additional logic to create repo on GitHub
                # For now, just report it would need creation
                results["skipped"].append({
                    "path": repo_path, 
                    "reason": "Remote setup requires repository creation on GitHub"
                })
                continue
            
            # Push
            target_branch = branch or repo_info.get('current_branch', 'main')
            success, message = sync.push_repo(repo_path, target_branch, set_upstream=True)
            
            if success:
                results["pushed"].append({"path": repo_path, "message": message})
                click.echo(click.style(f"✅ {repo_info['name']}: {message}", fg="green"))
            else:
                results["failed"].append({"path": repo_path, "reason": message})
                click.echo(click.style(f"❌ {repo_info['name']}: {message}", fg="red"))
    
    # Summary
    click.echo(f"\n{'='*50}")
    click.echo(f"Total: {len(results['pushed'])} pushed, {len(results['failed'])} failed, {len(results['skipped'])} skipped")
    
    if results["failed"]:
        sys.exit(1)


@cli.command()
@click.argument('repos', nargs=-1, required=True)
@click.option('--unstar', is_flag=True, help='Unstar instead of star')
@click.pass_context
def star(ctx, repos, unstar):
    """Star or unstar repositories."""
    gh = ctx.obj['gh']
    
    parsed_repos = []
    for repo in repos:
        if '/' in repo:
            parts = repo.split('/')
            parsed_repos.append((parts[0], parts[1]))
        else:
            # Assume user's own repo
            success, user_data = gh.get_authenticated_user()
            if success:
                parsed_repos.append((user_data.get('login'), repo))
            else:
                click.echo(click.style("Could not determine user", fg="red"), err=True)
                sys.exit(1)
    
    action = "Unstarring" if unstar else "Starring"
    click.echo(f"{action} {len(parsed_repos)} repositories...")
    
    if unstar:
        results = gh.batch_unstar_repos(parsed_repos)
    else:
        results = gh.batch_star_repos(parsed_repos)
    
    for repo in results["successful"]:
        click.echo(click.style(f"✅ {action.rstrip('ing')}ed: {repo}", fg="green"))
    
    for repo in results["failed"]:
        click.echo(click.style(f"❌ Failed: {repo}", fg="red"))
    
    if results["failed"]:
        sys.exit(1)


@cli.command()
@click.pass_context
def rate_limit(ctx):
    """Check GitHub API rate limit status."""
    gh = ctx.obj['gh']
    
    success, data = gh.get_rate_limit()
    
    if success:
        core = data.get('resources', {}).get('core', {})
        limit = core.get('limit', 0)
        remaining = core.get('remaining', 0)
        reset_time = core.get('reset', 0)
        
        from datetime import datetime
        reset_dt = datetime.fromtimestamp(reset_time)
        
        usage_pct = ((limit - remaining) / limit) * 100 if limit > 0 else 0
        
        color = "green" if remaining > limit * 0.5 else "yellow" if remaining > limit * 0.2 else "red"
        
        click.echo(f"\n{'GitHub API Rate Limit':<25}")
        click.echo("=" * 25)
        click.echo(f"{'Limit':<20} {limit}")
        click.echo(click.style(f"{'Remaining':<20} {remaining}", fg=color))
        click.echo(f"{'Used':<20} {limit - remaining} ({usage_pct:.1f}%)")
        click.echo(f"{'Resets at':<20} {reset_dt.strftime('%Y-%m-%d %H:%M:%S')}")
    else:
        click.echo(click.style(f"Error: {data}", fg="red"), err=True)


if __name__ == '__main__':
    cli()
