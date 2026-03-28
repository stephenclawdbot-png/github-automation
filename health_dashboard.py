"""Repository health dashboard and metrics aggregation."""
import os
from datetime import datetime, timedelta
from typing import List, Dict, Tuple, Optional
from dateutil import parser as date_parser
from gh_manager import GitHubManager


class HealthDashboard:
    """Generate health metrics and reports for GitHub repositories."""
    
    def __init__(self, github_manager: Optional[GitHubManager] = None):
        """Initialize with optional GitHub manager."""
        self.gh = github_manager or GitHubManager()
        self.metrics_cache = {}
    
    def aggregate_open_issues(
        self, 
        repos: List[Tuple[str, str]],
        include_pull_requests: bool = False
    ) -> Dict[str, any]:
        """
        Aggregate open issues across multiple repositories.
        
        Args:
            repos: List of (owner, repo) tuples
            include_pull_requests: Whether to include PRs in count
            
        Returns:
            Dict with aggregated issue data
        """
        results = {
            "total_repos": len(repos),
            "total_issues": 0,
            "repos_with_issues": 0,
            "repos_without_issues": 0,
            "issue_breakdown": [],
            "errors": []
        }
        
        for owner, repo in repos:
            success, data = self.gh.get_repo_issues(owner, repo, state="open")
            
            if not success:
                results["errors"].append({
                    "repo": f"{owner}/{repo}",
                    "error": data.get("error", "Unknown error")
                })
                continue
            
            issue_count = len(data)
            results["total_issues"] += issue_count
            
            if issue_count > 0:
                results["repos_with_issues"] += 1
            else:
                results["repos_without_issues"] += 1
            
            # Get labels breakdown
            label_counts = {}
            for issue in data:
                for label in issue.get("labels", []):
                    label_name = label.get("name", "unknown")
                    label_counts[label_name] = label_counts.get(label_name, 0) + 1
            
            results["issue_breakdown"].append({
                "repo": f"{owner}/{repo}",
                "count": issue_count,
                "labels": label_counts,
                "oldest_issue": min(
                    [i.get("created_at") for i in data],
                    default=None
                ) if data else None
            })
        
        return results
    
    def find_repos_without_readme(
        self, 
        repos: List[Tuple[str, str]]
    ) -> List[Dict]:
        """
        Find repositories that are missing a README file.
        
        Args:
            repos: List of (owner, repo) tuples
            
        Returns:
            List of repos without README
        """
        no_readme = []
        
        for owner, repo in repos:
            success, data = self.gh.get_readme_content(owner, repo)
            
            if not success:
                # Also check if repo exists
                exists, _ = self.gh.get_repo_metadata(owner, repo)
                if exists:
                    no_readme.append({
                        "repo": f"{owner}/{repo}",
                        "reason": "README not found"
                    })
        
        return no_readme
    
    def find_outdated_readmes(
        self, 
        repos: List[Tuple[str, str]],
        days_threshold: int = 90
    ) -> List[Dict]:
        """
        Find repositories with outdated README files.
        
        Args:
            repos: List of (owner, repo) tuples
            days_threshold: Number of days without README update to be considered outdated
            
        Returns:
            List of repos with outdated READMEs
        """
        outdated = []
        threshold_date = datetime.now() - timedelta(days=days_threshold)
        
        for owner, repo in repos:
            success, data = self.gh.get_readme_content(owner, repo)
            
            if success:
                # Check README last update
                content_sha = data.get("sha")
                
                # Get commits for README file
                commits_success, commits = self.gh._make_request(
                    f"/repos/{owner}/{repo}/commits",
                    params={"path": "README.md", "per_page": 1}
                )
                
                if commits_success and commits:
                    last_commit_date = commits[0].get("commit", {}).get("committer", {}).get("date")
                    if last_commit_date:
                        commit_dt = date_parser.parse(last_commit_date)
                        if commit_dt.replace(tzinfo=None) < threshold_date:
                            outdated.append({
                                "repo": f"{owner}/{repo}",
                                "last_readme_update": last_commit_date,
                                "days_since_update": (datetime.now() - commit_dt.replace(tzinfo=None)).days
                            })
        
        return outdated
    
    def find_stale_repos(
        self, 
        repos: List[Tuple[str, str]],
        days_threshold: int = 30
    ) -> List[Dict]:
        """
        Find repositories with no commits in the specified number of days.
        
        Args:
            repos: List of (owner, repo) tuples
            days_threshold: Days since last commit to be considered stale
            
        Returns:
            List of stale repos
        """
        stale = []
        threshold_date = datetime.now() - timedelta(days=days_threshold)
        since_iso = threshold_date.isoformat()
        
        for owner, repo in repos:
            # Get recent commits
            success, commits = self.gh.get_repo_commits(
                owner, repo,
                since=since_iso
            )
            
            if not success:
                continue
            
            if not commits:
                # No commits since threshold - get last commit date
                last_success, last_commits = self.gh.get_repo_commits(
                    owner, repo, per_page=1
                )
                
                last_commit_date = None
                if last_success and last_commits:
                    last_commit_date = last_commits[0].get("commit", {}).get("committer", {}).get("date")
                
                stale.append({
                    "repo": f"{owner}/{repo}",
                    "last_commit": last_commit_date,
                    "days_inactive": days_threshold if not last_commit_date else 
                        (datetime.now() - date_parser.parse(last_commit_date).replace(tzinfo=None)).days
                })
        
        return stale
    
    def generate_health_report(
        self, 
        username: Optional[str] = None,
        stale_days: int = 30,
        readme_days: int = 90
    ) -> str:
        """
        Generate a comprehensive markdown health report.
        
        Args:
            username: GitHub username (None for authenticated user)
            stale_days: Days to consider a repo stale
            readme_days: Days to consider README outdated
            
        Returns:
            Markdown formatted report string
        """
        # Get all repos
        success, repos_data = self.gh.list_user_repos(username)
        
        if not success:
            return f"# Health Report Generation Failed\n\nError: {repos_data}"
        
        # Build repo list
        repo_list = []
        for repo in repos_data:
            owner = repo.get("owner", {}).get("login")
            name = repo.get("name")
            if owner and name:
                repo_list.append((owner, name))
        
        # Collect metrics
        stale_repos = self.find_stale_repos(repo_list, stale_days)
        no_readme = self.find_repos_without_readme(repo_list)
        outdated_readmes = self.find_outdated_readmes(repo_list, readme_days)
        issues_data = self.aggregate_open_issues(repo_list)
        
        # Generate report
        lines = []
        lines.append("# GitHub Repository Health Report")
        lines.append("")
        lines.append(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"**User:** {username or 'Authenticated User'}")
        lines.append("")
        
        # Summary section
        lines.append("## 📊 Summary")
        lines.append("")
        lines.append(f"- **Total Repositories:** {len(repo_list)}")
        lines.append(f"- **Stale Repositories (>{stale_days}d):** {len(stale_repos)}")
        lines.append(f"- **Missing README:** {len(no_readme)}")
        lines.append(f"- **Outdated README (>{readme_days}d):** {len(outdated_readmes)}")
        lines.append(f"- **Total Open Issues:** {issues_data['total_issues']}")
        lines.append(f"- **Repos with Issues:** {issues_data['repos_with_issues']}")
        lines.append("")
        
        # Stale repos section
        lines.append(f"## 🕒 Stale Repositories (No commits in {stale_days}+ days)")
        lines.append("")
        if stale_repos:
            lines.append("| Repository | Last Commit | Days Inactive |")
            lines.append("|------------|-------------|---------------|")
            for repo in sorted(stale_repos, key=lambda x: x["days_inactive"], reverse=True):
                last_commit = repo.get("last_commit", "Unknown")[:10] if repo.get("last_commit") else "Unknown"
                lines.append(f"| {repo['repo']} | {last_commit} | {repo['days_inactive']} |")
        else:
            lines.append("*All repositories have recent activity* ✅")
        lines.append("")
        
        # README issues section
        lines.append("## 📄 README Status")
        lines.append("")
        
        if no_readme:
            lines.append("### Missing README")
            lines.append("")
            for repo in no_readme:
                lines.append(f"- ❌ {repo['repo']}")
            lines.append("")
        else:
            lines.append("*All repositories have README files* ✅")
            lines.append("")
        
        if outdated_readmes:
            lines.append(f"### Outdated README (>{readme_days} days)")
            lines.append("")
            lines.append("| Repository | Last Update | Days Ago |")
            lines.append("|------------|-------------|----------|")
            for repo in outdated_readmes:
                lines.append(f"| {repo['repo']} | {repo['last_readme_update'][:10]} | {repo['days_since_update']} |")
            lines.append("")
        
        # Issues section
        lines.append("## 🐛 Open Issues")
        lines.append("")
        if issues_data["total_issues"] > 0:
            lines.append(f"**Total:** {issues_data['total_issues']} issues across {issues_data['repos_with_issues']} repositories")
            lines.append("")
            lines.append("### Repositories with Issues")
            lines.append("")
            
            # Filter to repos with issues
            repos_with_issues = [r for r in issues_data["issue_breakdown"] if r["count"] > 0]
            repos_with_issues.sort(key=lambda x: x["count"], reverse=True)
            
            lines.append("| Repository | Issues | Labels |")
            lines.append("|------------|--------|--------|")
            for item in repos_with_issues[:20]:  # Show top 20
                labels = ", ".join([f"`{k}`" for k in list(item["labels"].keys())[:3]])
                lines.append(f"| {item['repo']} | {item['count']} | {labels} |")
            
            if len(repos_with_issues) > 20:
                lines.append(f"| ... and {len(repos_with_issues) - 20} more | | |")
            lines.append("")
        else:
            lines.append("*No open issues* ✅")
            lines.append("")
        
        # Errors section
        if issues_data.get("errors"):
            lines.append("## ⚠️ Errors")
            lines.append("")
            for error in issues_data["errors"]:
                lines.append(f"- {error['repo']}: {error['error']}")
            lines.append("")
        
        lines.append("---")
        lines.append(f"*Report generated by GitHub Automation CLI*")
        
        return "\n".join(lines)
    
    def save_report(self, report: str, output_path: str) -> bool:
        """Save the health report to a file."""
        try:
            with open(output_path, 'w') as f:
                f.write(report)
            return True
        except Exception as e:
            print(f"Error saving report: {e}")
            return False
