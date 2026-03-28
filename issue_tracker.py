"""Cross-repository issue tracking and management."""
from datetime import datetime, timedelta
from typing import List, Dict, Tuple, Optional, Any
from dateutil import parser as date_parser
import re

from gh_manager import GitHubManager


class IssueTracker:
    """Track and manage issues across multiple GitHub repositories."""
    
    def __init__(self, github_manager: Optional[GitHubManager] = None):
        """Initialize with optional GitHub manager."""
        self.gh = github_manager or GitHubManager()
    
    def create_issue(
        self,
        owner: str,
        repo: str,
        title: str,
        body: Optional[str] = None,
        labels: Optional[List[str]] = None,
        assignees: Optional[List[str]] = None,
        milestone: Optional[int] = None
    ) -> Tuple[bool, Dict]:
        """
        Create a new issue in a repository.
        
        Args:
            owner: Repository owner
            repo: Repository name
            title: Issue title
            body: Issue body (markdown supported)
            labels: List of label names
            assignees: List of usernames to assign
            milestone: Milestone number
            
        Returns:
            Tuple of (success, issue_data or error)
        """
        endpoint = f"/repos/{owner}/{repo}/issues"
        
        data = {"title": title}
        if body:
            data["body"] = body
        if labels:
            data["labels"] = labels
        if assignees:
            data["assignees"] = assignees
        if milestone:
            data["milestone"] = milestone
        
        return self.gh._make_request(endpoint, method="POST", data=data)
    
    def batch_create_issues(
        self,
        repos: List[Tuple[str, str]],
        title: str,
        body: Optional[str] = None,
        labels: Optional[List[str]] = None
    ) -> Dict[str, List]:
        """
        Create the same issue across multiple repositories.
        
        Args:
            repos: List of (owner, repo) tuples
            title: Issue title
            body: Issue body
            labels: List of label names
            
        Returns:
            Dict with successful, failed, and skipped results
        """
        results = {
            "successful": [],
            "failed": [],
            "skipped": []
        }
        
        for owner, repo in repos:
            # Check if similar issue already exists
            existing = self.search_similar_issues(owner, repo, title)
            if existing:
                results["skipped"].append({
                    "repo": f"{owner}/{repo}",
                    "reason": f"Similar issue exists: #{existing[0]['number']}"
                })
                continue
            
            success, data = self.create_issue(
                owner, repo, title, body, labels
            )
            
            if success:
                results["successful"].append({
                    "repo": f"{owner}/{repo}",
                    "issue_number": data.get("number"),
                    "url": data.get("html_url")
                })
            else:
                results["failed"].append({
                    "repo": f"{owner}/{repo}",
                    "error": data.get("error", "Unknown error")
                })
        
        return results
    
    def update_issue(
        self,
        owner: str,
        repo: str,
        issue_number: int,
        title: Optional[str] = None,
        body: Optional[str] = None,
        state: Optional[str] = None,
        labels: Optional[List[str]] = None,
        assignees: Optional[List[str]] = None
    ) -> Tuple[bool, Dict]:
        """
        Update an existing issue.
        
        Args:
            owner: Repository owner
            repo: Repository name
            issue_number: Issue number to update
            title: New title (optional)
            body: New body (optional)
            state: 'open' or 'closed'
            labels: Replace labels (optional)
            assignees: Replace assignees (optional)
            
        Returns:
            Tuple of (success, issue_data or error)
        """
        endpoint = f"/repos/{owner}/{repo}/issues/{issue_number}"
        
        data = {}
        if title:
            data["title"] = title
        if body:
            data["body"] = body
        if state:
            data["state"] = state
        if labels is not None:
            data["labels"] = labels
        if assignees is not None:
            data["assignees"] = assignees
        
        if not data:
            return False, {"error": "No fields to update"}
        
        return self.gh._make_request(endpoint, method="PATCH", data=data)
    
    def close_issue(
        self,
        owner: str,
        repo: str,
        issue_number: int,
        comment: Optional[str] = None
    ) -> Tuple[bool, Dict]:
        """
        Close an issue with optional closing comment.
        
        Args:
            owner: Repository owner
            repo: Repository name
            issue_number: Issue number to close
            comment: Optional comment to add before closing
            
        Returns:
            Tuple of (success, issue_data or error)
        """
        # Add comment first if provided
        if comment:
            self.add_comment(owner, repo, issue_number, comment)
        
        # Close the issue
        return self.update_issue(owner, repo, issue_number, state="closed")
    
    def batch_close_issues(
        self,
        issues: List[Tuple[str, str, int]],
        comment: Optional[str] = None
    ) -> Dict[str, List]:
        """
        Close multiple issues across repositories.
        
        Args:
            issues: List of (owner, repo, issue_number) tuples
            comment: Optional closing comment for all issues
            
        Returns:
            Dict with successful and failed results
        """
        results = {"successful": [], "failed": []}
        
        for owner, repo, issue_number in issues:
            success, data = self.close_issue(owner, repo, issue_number, comment)
            
            if success:
                results["successful"].append(f"{owner}/{repo}#{issue_number}")
            else:
                results["failed"].append({
                    "issue": f"{owner}/{repo}#{issue_number}",
                    "error": data.get("error", "Unknown error")
                })
        
        return results
    
    def add_comment(
        self,
        owner: str,
        repo: str,
        issue_number: int,
        body: str
    ) -> Tuple[bool, Dict]:
        """
        Add a comment to an issue.
        
        Args:
            owner: Repository owner
            repo: Repository name
            issue_number: Issue number
            body: Comment body (markdown supported)
            
        Returns:
            Tuple of (success, comment_data or error)
        """
        endpoint = f"/repos/{owner}/{repo}/issues/{issue_number}/comments"
        return self.gh._make_request(endpoint, method="POST", data={"body": body})
    
    def get_issue_details(
        self,
        owner: str,
        repo: str,
        issue_number: int
    ) -> Tuple[bool, Dict]:
        """
        Get detailed information about a specific issue.
        
        Args:
            owner: Repository owner
            repo: Repository name
            issue_number: Issue number
            
        Returns:
            Tuple of (success, issue_data or error)
        """
        endpoint = f"/repos/{owner}/{repo}/issues/{issue_number}"
        return self.gh._make_request(endpoint)
    
    def list_repo_issues(
        self,
        owner: str,
        repo: str,
        state: str = "open",
        labels: Optional[List[str]] = None,
        assignee: Optional[str] = None,
        sort: str = "created",
        direction: str = "desc",
        per_page: int = 100
    ) -> Tuple[bool, List[Dict]]:
        """
        List issues in a repository with filtering and sorting.
        
        Args:
            owner: Repository owner
            repo: Repository name
            state: 'open', 'closed', or 'all'
            labels: Filter by label names
            assignee: Filter by assignee username (use '*' for any, 'none' for unassigned)
            sort: 'created', 'updated', 'comments'
            direction: 'asc' or 'desc'
            per_page: Results per page
            
        Returns:
            Tuple of (success, issues_list or error)
        """
        endpoint = f"/repos/{owner}/{repo}/issues"
        
        all_issues = []
        page = 1
        
        while True:
            params = {
                "state": state,
                "sort": sort,
                "direction": direction,
                "per_page": min(per_page, 100),
                "page": page
            }
            
            if labels:
                params["labels"] = ",".join(labels)
            if assignee:
                params["assignee"] = assignee
            
            success, data = self.gh._make_request(endpoint, params=params)
            
            if not success:
                return False, data
            
            if not data:
                break
            
            # Filter out pull requests (they appear as issues in the API)
            actual_issues = [i for i in data if "pull_request" not in i]
            all_issues.extend(actual_issues)
            
            if len(data) < per_page:
                break
            
            page += 1
            
            if page > 100:  # Safety limit
                break
        
        return True, all_issues
    
    def search_similar_issues(
        self,
        owner: str,
        repo: str,
        title: str,
        threshold: int = 80
    ) -> List[Dict]:
        """
        Search for issues with similar titles.
        
        Args:
            owner: Repository owner
            repo: Repository name
            title: Title to search for
            threshold: Similarity threshold (0-100)
            
        Returns:
            List of similar issues
        """
        success, issues = self.list_repo_issues(owner, repo, state="open")
        
        if not success:
            return []
        
        similar = []
        title_lower = title.lower()
        
        for issue in issues:
            issue_title = issue.get("title", "").lower()
            # Simple similarity check - contains or word overlap
            if title_lower in issue_title or issue_title in title_lower:
                similar.append(issue)
            else:
                # Check word overlap
                title_words = set(title_lower.split())
                issue_words = set(issue_title.split())
                overlap = len(title_words & issue_words)
                if len(title_words) > 0 and (overlap / len(title_words)) * 100 >= threshold:
                    similar.append(issue)
        
        return similar
    
    def get_issue_statistics(
        self,
        repos: List[Tuple[str, str]]
    ) -> Dict[str, Any]:
        """
        Get comprehensive issue statistics across repositories.
        
        Args:
            repos: List of (owner, repo) tuples
            
        Returns:
            Dict with issue statistics
        """
        stats = {
            "total_repos": len(repos),
            "total_open": 0,
            "total_closed": 0,
            "by_repos": {},
            "by_labels": {},
            "oldest_open": None,
            "recently_closed": [],
            "unassigned": 0,
            "errors": []
        }
        
        for owner, repo in repos:
            repo_key = f"{owner}/{repo}"
            
            # Get open issues
            open_success, open_issues = self.list_repo_issues(
                owner, repo, state="open"
            )
            
            if not open_success:
                stats["errors"].append({
                    "repo": repo_key,
                    "error": open_issues.get("error", "Unknown error")
                })
                continue
            
            # Get closed issues (last 30 days)
            thirty_days_ago = (datetime.now() - timedelta(days=30)).isoformat()
            closed_success, closed_issues = self.list_repo_issues(
                owner, repo, state="closed"
            )
            
            stats["total_open"] += len(open_issues)
            stats["by_repos"][repo_key] = {
                "open": len(open_issues),
                "closed": len(closed_issues) if closed_success else 0
            }
            
            # Process open issues
            for issue in open_issues:
                # Track labels
                for label in issue.get("labels", []):
                    label_name = label.get("name", "unknown")
                    stats["by_labels"][label_name] = stats["by_labels"].get(label_name, 0) + 1
                
                # Check if unassigned
                if not issue.get("assignees"):
                    stats["unassigned"] += 1
                
                # Track oldest
                created_at = issue.get("created_at")
                if created_at:
                    if not stats["oldest_open"] or created_at < stats["oldest_open"]["date"]:
                        stats["oldest_open"] = {
                            "repo": repo_key,
                            "number": issue.get("number"),
                            "title": issue.get("title"),
                            "date": created_at,
                            "days_open": (datetime.now() - date_parser.parse(created_at).replace(tzinfo=None)).days
                        }
            
            # Process closed issues
            if closed_success:
                for issue in closed_issues:
                    closed_at = issue.get("closed_at")
                    if closed_at:
                        closed_dt = date_parser.parse(closed_at).replace(tzinfo=None)
                        if (datetime.now() - closed_dt).days <= 30:
                            stats["recently_closed"].append({
                                "repo": repo_key,
                                "number": issue.get("number"),
                                "title": issue.get("title"),
                                "closed_at": closed_at
                            })
                
                stats["total_closed"] += len(closed_issues)
        
        return stats
    
    def find_issues_by_pattern(
        self,
        repos: List[Tuple[str, str]],
        pattern: str,
        search_in: str = "title"
    ) -> List[Dict]:
        """
        Find issues matching a pattern across repositories.
        
        Args:
            repos: List of (owner, repo) tuples
            pattern: Regex pattern to search for
            search_in: 'title', 'body', or 'both'
            
        Returns:
            List of matching issues with details
        """
        matches = []
        regex = re.compile(pattern, re.IGNORECASE)
        
        for owner, repo in repos:
            success, issues = self.list_repo_issues(owner, repo, state="all")
            
            if not success:
                continue
            
            for issue in issues:
                found = False
                
                if search_in in ("title", "both"):
                    if regex.search(issue.get("title", "")):
                        found = True
                
                if search_in in ("body", "both"):
                    if regex.search(issue.get("body", "") or ""):
                        found = True
                
                if found:
                    matches.append({
                        "repo": f"{owner}/{repo}",
                        "number": issue.get("number"),
                        "title": issue.get("title"),
                        "state": issue.get("state"),
                        "url": issue.get("html_url"),
                        "created_at": issue.get("created_at")
                    })
        
        return matches
    
    def generate_issue_report(
        self,
        repos: List[Tuple[str, str]],
        include_closed: bool = False
    ) -> str:
        """
        Generate a markdown report of issues across repositories.
        
        Args:
            repos: List of (owner, repo) tuples
            include_closed: Whether to include recently closed issues
            
        Returns:
            Markdown formatted report
        """
        stats = self.get_issue_statistics(repos)
        
        lines = []
        lines.append("# Cross-Repository Issue Report")
        lines.append("")
        lines.append(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"**Repositories:** {stats['total_repos']}")
        lines.append("")
        
        # Summary
        lines.append("## 📊 Summary")
        lines.append("")
        lines.append(f"- **Total Open Issues:** {stats['total_open']}")
        if include_closed:
            lines.append(f"- **Total Closed Issues:** {stats['total_closed']}")
            lines.append(f"- **Recently Closed (30d):** {len(stats['recently_closed'])}")
        lines.append(f"- **Unassigned:** {stats['unassigned']}")
        lines.append("")
        
        # By repository
        lines.append("## 📁 By Repository")
        lines.append("")
        lines.append("| Repository | Open | Closed |")
        lines.append("|------------|------|--------|")
        
        for repo_key, counts in sorted(stats["by_repos"].items()):
            closed_count = counts.get("closed", 0)
            lines.append(f"| {repo_key} | {counts['open']} | {closed_count} |")
        lines.append("")
        
        # By labels
        if stats["by_labels"]:
            lines.append("## 🏷️ By Labels")
            lines.append("")
            lines.append("| Label | Count |")
            lines.append("|-------|-------|")
            for label, count in sorted(stats["by_labels"].items(), key=lambda x: -x[1]):
                lines.append(f"| `{label}` | {count} |")
            lines.append("")
        
        # Oldest open issues
        if stats["oldest_open"]:
            lines.append("## 🕒 Oldest Open Issue")
            lines.append("")
            oldest = stats["oldest_open"]
            lines.append(f"> **{oldest['repo']}** #{oldest['number']}")
            lines.append(f"> *{oldest['title']}*")
            lines.append(f"> Opened: {oldest['date'][:10]} ({oldest['days_open']} days ago)")
            lines.append("")
        
        # Recently closed
        if include_closed and stats["recently_closed"]:
            lines.append("## ✅ Recently Closed (30 days)")
            lines.append("")
            for issue in stats["recently_closed"][:10]:
                lines.append(f"- **{issue['repo']}** #{issue['number']}: {issue['title']}")
            lines.append("")
        
        # Errors
        if stats.get("errors"):
            lines.append("## ⚠️ Errors")
            lines.append("")
            for error in stats["errors"]:
                lines.append(f"- {error['repo']}: {error['error']}")
            lines.append("")
        
        lines.append("---")
        lines.append("*Generated by GitHub Automation CLI*")
        
        return "\n".join(lines)

    def sync_labels_across_repos(
        self,
        source_owner: str,
        source_repo: str,
        target_repos: List[Tuple[str, str]],
        delete_missing: bool = False
    ) -> Dict[str, Any]:
        """
        Sync labels from source repository to target repositories.
        
        Args:
            source_owner: Source repository owner
            source_repo: Source repository name
            target_repos: List of target (owner, repo) tuples
            delete_missing: Whether to delete labels not in source
            
        Returns:
            Dict with sync results
        """
        results = {
            "source": f"{source_owner}/{source_repo}",
            "created": [],
            "updated": [],
            "errors": []
        }
        
        # Get labels from source
        success, source_labels = self.gh._make_request(
            f"/repos/{source_owner}/{source_repo}/labels",
            params={"per_page": 100}
        )
        
        if not success:
            return {"error": "Failed to fetch source labels"}
        
        for target_owner, target_repo in target_repos:
            target_key = f"{target_owner}/{target_repo}"
            
            # Get existing labels on target
            success, target_labels = self.gh._make_request(
                f"/repos/{target_owner}/{target_repo}/labels",
                params={"per_page": 100}
            )
            
            if not success:
                results["errors"].append({
                    "repo": target_key,
                    "error": "Failed to fetch labels"
                })
                continue
            
            target_label_map = {l["name"]: l for l in target_labels} if target_labels else {}
            
            # Create or update labels
            for label in source_labels:
                label_name = label["name"]
                label_data = {
                    "name": label_name,
                    "color": label["color"],
                    "description": label.get("description", "")
                }
                
                if label_name in target_label_map:
                    # Update existing
                    endpoint = f"/repos/{target_owner}/{target_repo}/labels/{label_name}"
                    success, _ = self.gh._make_request(endpoint, method="PATCH", data=label_data)
                    if success:
                        results["updated"].append(f"{target_key}:{label_name}")
                    else:
                        results["errors"].append({
                            "repo": target_key,
                            "label": label_name,
                            "error": "Failed to update"
                        })
                else:
                    # Create new
                    endpoint = f"/repos/{target_owner}/{target_repo}/labels"
                    success, _ = self.gh._make_request(endpoint, method="POST", data=label_data)
                    if success:
                        results["created"].append(f"{target_key}:{label_name}")
                    else:
                        results["errors"].append({
                            "repo": target_key,
                            "label": label_name,
                            "error": "Failed to create"
                        })
        
        return results