"""GitHub API wrapper for multi-repository operations."""
import requests
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime
from config import Config


class GitHubManager:
    """Core class for GitHub repository operations."""
    
    def __init__(self):
        """Initialize the GitHub manager with authentication."""
        self.base_url = Config.GITHUB_API_BASE_URL
        self.session = requests.Session()
        self.session.headers.update(Config.get_headers())
        self._rate_limit_remaining = None
        self._rate_limit_reset = None
    
    def _make_request(
        self, 
        endpoint: str, 
        method: str = "GET", 
        params: Optional[Dict] = None,
        data: Optional[Dict] = None
    ) -> Tuple[bool, Any]:
        """Make an authenticated request to the GitHub API."""
        url = f"{self.base_url}{endpoint}" if not endpoint.startswith("http") else endpoint
        
        try:
            if method == "GET":
                response = self.session.get(url, params=params, timeout=30)
            elif method == "POST":
                response = self.session.post(url, json=data, timeout=30)
            elif method == "PUT":
                response = self.session.put(url, json=data, timeout=30)
            elif method == "PATCH":
                response = self.session.patch(url, json=data, timeout=30)
            elif method == "DELETE":
                response = self.session.delete(url, timeout=30)
            else:
                response = self.session.request(method, url, json=data, timeout=30)
            
            # Update rate limit tracking
            self._rate_limit_remaining = response.headers.get("X-RateLimit-Remaining")
            self._rate_limit_reset = response.headers.get("X-RateLimit-Reset")
            
            if response.status_code == 204:  # No content (e.g., for DELETE)
                return True, None
            
            if response.status_code in [200, 201, 202]:
                return True, response.json()
            elif response.status_code == 404:
                return False, {"error": "Not found", "status": 404}
            elif response.status_code == 401:
                return False, {"error": "Unauthorized - check your GITHUB_TOKEN", "status": 401}
            elif response.status_code == 403:
                return False, {"error": "Forbidden - rate limit or permissions", "status": 403}
            else:
                return False, {
                    "error": response.text,
                    "status": response.status_code
                }
                
        except requests.exceptions.Timeout:
            return False, {"error": "Request timed out"}
        except requests.exceptions.RequestException as e:
            return False, {"error": str(e)}
    
    def get_authenticated_user(self) -> Tuple[bool, Dict]:
        """Get the currently authenticated user."""
        return self._make_request("/user")
    
    def list_user_repos(
        self, 
        username: Optional[str] = None, 
        per_page: int = 100,
        repo_type: str = "all",
        sort: str = "updated"
    ) -> Tuple[bool, List[Dict]]:
        """
        List all repositories for a user with pagination support.
        
        Args:
            username: GitHub username (None for authenticated user)
            per_page: Number of repos per page (max 100)
            repo_type: Type of repos (all, owner, member)
            sort: Sort field (created, updated, pushed, full_name)
            
        Returns:
            Tuple of (success, repos_list or error)
        """
        repos = []
        page = 1
        
        if username:
            endpoint = f"/users/{username}/repos"
        else:
            endpoint = "/user/repos"
        
        while True:
            params = {
                "per_page": min(per_page, 100),
                "page": page,
                "type": repo_type,
                "sort": sort
            }
            
            success, data = self._make_request(endpoint, params=params)
            
            if not success:
                return False, data
            
            if not data:
                break
            
            repos.extend(data)
            
            # Check if we've fetched all repos
            if len(data) < per_page:
                break
            
            page += 1
            
            # Safety limit to prevent infinite loops
            if page > 100:
                break
        
        return True, repos
    
    def get_repo_metadata(self, owner: str, repo: str) -> Tuple[bool, Dict]:
        """
        Get detailed metadata for a specific repository.
        
        Returns metadata including:
        - stars, forks, open_issues_count
        - created_at, updated_at, pushed_at
        - description, language, visibility
        - has_readme (inferred from topics/size)
        """
        endpoint = f"/repos/{owner}/{repo}"
        success, data = self._make_request(endpoint)
        
        if not success:
            return False, data
        
        # Enrich with additional info
        metadata = {
            "name": data.get("name"),
            "full_name": data.get("full_name"),
            "description": data.get("description"),
            "url": data.get("html_url"),
            "stars": data.get("stargazers_count", 0),
            "forks": data.get("forks_count", 0),
            "open_issues": data.get("open_issues_count", 0),
            "language": data.get("language"),
            "visibility": data.get("visibility"),
            "created_at": data.get("created_at"),
            "updated_at": data.get("updated_at"),
            "pushed_at": data.get("pushed_at"),
            "default_branch": data.get("default_branch", "main"),
            "archived": data.get("archived", False),
            "fork": data.get("fork", False),
            "topics": data.get("topics", []),
            "size": data.get("size", 0),
        }
        
        # Check if repo has README
        has_readme, _ = self._make_request(f"/repos/{owner}/{repo}/readme")
        metadata["has_readme"] = has_readme
        
        return True, metadata
    
    def get_repo_issues(
        self, 
        owner: str, 
        repo: str, 
        state: str = "open",
        per_page: int = 100
    ) -> Tuple[bool, List[Dict]]:
        """Get issues for a repository."""
        issues = []
        page = 1
        
        while True:
            params = {
                "state": state,
                "per_page": min(per_page, 100),
                "page": page
            }
            
            success, data = self._make_request(
                f"/repos/{owner}/{repo}/issues",
                params=params
            )
            
            if not success:
                return False, data
            
            if not data:
                break
            
            # Filter out pull requests (they're returned as issues)
            actual_issues = [i for i in data if "pull_request" not in i]
            issues.extend(actual_issues)
            
            if len(data) < per_page:
                break
            
            page += 1
            
            # Safety limit
            if page > 100:
                break
        
        return True, issues
    
    def get_repo_commits(
        self, 
        owner: str, 
        repo: str, 
        since: Optional[str] = None,
        per_page: int = 100
    ) -> Tuple[bool, List[Dict]]:
        """Get commits for a repository."""
        params = {"per_page": min(per_page, 100)}
        if since:
            params["since"] = since
        
        return self._make_request(
            f"/repos/{owner}/{repo}/commits",
            params=params
        )
    
    def star_repo(self, owner: str, repo: str) -> Tuple[bool, Any]:
        """Star a repository."""
        return self._make_request(
            f"/user/starred/{owner}/{repo}",
            method="PUT"
        )
    
    def unstar_repo(self, owner: str, repo: str) -> Tuple[bool, Any]:
        """Unstar a repository."""
        return self._make_request(
            f"/user/starred/{owner}/{repo}",
            method="DELETE"
        )
    
    def check_starred(self, owner: str, repo: str) -> bool:
        """Check if a repository is starred by the authenticated user."""
        success, _ = self._make_request(f"/user/starred/{owner}/{repo}")
        return success
    
    def batch_star_repos(self, repos: List[Tuple[str, str]]) -> Dict[str, Any]:
        """
        Star multiple repositories in batch.
        
        Args:
            repos: List of (owner, repo) tuples
            
        Returns:
            Dict with results for each operation
        """
        results = {"successful": [], "failed": []}
        
        for owner, repo in repos:
            success, _ = self.star_repo(owner, repo)
            if success:
                results["successful"].append(f"{owner}/{repo}")
            else:
                results["failed"].append(f"{owner}/{repo}")
        
        return results
    
    def batch_unstar_repos(self, repos: List[Tuple[str, str]]) -> Dict[str, Any]:
        """
        Unstar multiple repositories in batch.
        
        Args:
            repos: List of (owner, repo) tuples
            
        Returns:
            Dict with results for each operation
        """
        results = {"successful": [], "failed": []}
        
        for owner, repo in repos:
            success, _ = self.unstar_repo(owner, repo)
            if success:
                results["successful"].append(f"{owner}/{repo}")
            else:
                results["failed"].append(f"{owner}/{repo}")
        
        return results
    
    def get_rate_limit(self) -> Tuple[bool, Dict]:
        """Get current rate limit status."""
        return self._make_request("/rate_limit")
    
    def get_readme_content(self, owner: str, repo: str) -> Tuple[bool, Any]:
        """Get the README metadata for a repository."""
        return self._make_request(f"/repos/{owner}/{repo}/readme")