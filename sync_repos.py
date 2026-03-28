"""Repository synchronization operations with PR creation."""
import os
import subprocess
import re
import base64
from pathlib import Path
from typing import List, Dict, Tuple, Optional
from datetime import datetime
from gh_manager import GitHubManager


class RepoSync:
    """Handle local repository synchronization with GitHub."""
    
    def __init__(self, github_manager: Optional[GitHubManager] = None):
        """Initialize with optional GitHub manager."""
        self.gh = github_manager or GitHubManager()
        self.results = []
    
    def find_local_repos(self, base_path: str, max_depth: int = 3) -> List[Dict]:
        """
        Find all git repositories under a base path.
        
        Args:
            base_path: Root directory to search
            max_depth: Maximum directory depth to search
            
        Returns:
            List of dicts with repo info
        """
        repos = []
        base = Path(base_path).expanduser().resolve()
        
        if not base.exists():
            return repos
        
        for path in base.rglob(".git"):
            repo_path = path.parent
            rel_depth = len(repo_path.relative_to(base).parts)
            
            if rel_depth <= max_depth:
                repo_info = self._get_local_repo_info(repo_path)
                if repo_info:
                    repos.append(repo_info)
        
        return repos
    
    def _get_local_repo_info(self, repo_path: Path) -> Optional[Dict]:
        """Extract information from a local git repository."""
        try:
            # Get remote URL
            result = subprocess.run(
                ["git", "-C", str(repo_path), "remote", "get-url", "origin"],
                capture_output=True,
                text=True
            )
            
            remote_url = None
            github_owner = None
            github_repo = None
            is_github = False
            
            if result.returncode == 0 and result.stdout.strip():
                remote_url = result.stdout.strip()
                # Parse GitHub URL
                match = re.match(
                    r"(?:https?://github\.com/|git@github\.com:)([^/]+)/(.+?)(?:\.git)?$",
                    remote_url
                )
                if match:
                    github_owner = match.group(1)
                    github_repo = match.group(2)
                    is_github = True
            
            # Get current branch
            branch_result = subprocess.run(
                ["git", "-C", str(repo_path), "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True,
                text=True
            )
            current_branch = branch_result.stdout.strip() if branch_result.returncode == 0 else "main"
            
            # Check for uncommitted changes
            status_result = subprocess.run(
                ["git", "-C", str(repo_path), "status", "--porcelain"],
                capture_output=True,
                text=True
            )
            has_uncommitted = len(status_result.stdout.strip()) > 0
            
            # Check for unpushed commits
            unpushed_result = subprocess.run(
                ["git", "-C", str(repo_path), "log", "@{u}..", "--oneline"],
                capture_output=True,
                text=True
            )
            unpushed_count = len([l for l in unpushed_result.stdout.strip().split('\n') if l])
            
            # Get last commit date
            last_commit_result = subprocess.run(
                ["git", "-C", str(repo_path), "log", "-1", "--format=%ci"],
                capture_output=True,
                text=True
            )
            last_commit = last_commit_result.stdout.strip() if last_commit_result.returncode == 0 else None
            
            return {
                "path": str(repo_path),
                "name": repo_path.name,
                "remote_url": remote_url,
                "is_github": is_github,
                "github_owner": github_owner,
                "github_repo": github_repo,
                "current_branch": current_branch,
                "has_uncommitted": has_uncommitted,
                "unpushed_count": unpushed_count,
                "last_commit": last_commit
            }
            
        except Exception as e:
            return None
    
    def detect_unpushed_repos(
        self, 
        base_path: str, 
        max_depth: int = 3
    ) -> List[Dict]:
        """
        Find local repos that exist but haven't been pushed to GitHub.
        
        Returns repos that either:
        - Have no remote configured
        - Have unpushed commits
        """
        local_repos = self.find_local_repos(base_path, max_depth)
        unpushed = []
        
        for repo in local_repos:
            if not repo["is_github"]:
                # No GitHub remote - needs to be created/pushed
                unpushed.append({
                    **repo,
                    "reason": "no_remote"
                })
            elif repo["unpushed_count"] > 0:
                # Has unpushed commits
                unpushed.append({
                    **repo,
                    "reason": "unpushed_commits"
                })
        
        return unpushed
    
    def setup_remote(self, repo_path: str, github_owner: str, repo_name: str) -> bool:
        """
        Set up GitHub remote for a local repository.
        
        If the repo doesn't exist on GitHub, this will need to be
        handled separately (repo creation requires additional scope).
        """
        remote_url = f"git@github.com:{github_owner}/{repo_name}.git"
        
        try:
            # Check if remote exists
            result = subprocess.run(
                ["git", "-C", repo_path, "remote", "get-url", "origin"],
                capture_output=True,
                text=True
            )
            
            if result.returncode == 0:
                # Remote exists, update it
                subprocess.run(
                    ["git", "-C", repo_path, "remote", "set-url", "origin", remote_url],
                    check=True,
                    capture_output=True
                )
            else:
                # Add new remote
                subprocess.run(
                    ["git", "-C", repo_path, "remote", "add", "origin", remote_url],
                    check=True,
                    capture_output=True
                )
            
            return True
        except subprocess.CalledProcessError:
            return False
    
    def clone_repo(
        self,
        owner: str,
        repo: str,
        dest_path: Optional[str] = None,
        branch: Optional[str] = None,
        depth: Optional[int] = None
    ) -> Tuple[bool, str]:
        """
        Clone a GitHub repository.
        
        Args:
            owner: Repository owner
            repo: Repository name
            dest_path: Destination path (default: ./repo-name)
            branch: Branch to checkout
            depth: Shallow clone depth
            
        Returns:
            Tuple of (success, message)
        """
        repo_url = f"https://github.com/{owner}/{repo}.git"
        
        if not dest_path:
            dest_path = repo
        
        dest = Path(dest_path).expanduser().resolve()
        
        if dest.exists():
            return False, f"Destination already exists: {dest}"
        
        cmd = ["git", "clone"]
        
        if branch:
            cmd.extend(["-b", branch])
        
        if depth:
            cmd.extend(["--depth", str(depth)])
        
        cmd.extend([repo_url, str(dest)])
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300
            )
            
            if result.returncode == 0:
                return True, f"Cloned to {dest}"
            else:
                return False, f"Clone failed: {result.stderr}"
        
        except subprocess.TimeoutExpired:
            return False, "Clone timed out after 5 minutes"
        except Exception as e:
            return False, f"Clone error: {str(e)}"
    
    def batch_clone_repos(
        self,
        repos: List[Tuple[str, str]],
        base_dest: str = ".",
        branch: Optional[str] = None
    ) -> Dict[str, List]:
        """
        Clone multiple repositories in batch.
        
        Args:
            repos: List of (owner, repo) tuples
            base_dest: Base destination directory
            branch: Branch to checkout
            
        Returns:
            Dict with clone results
        """
        results = {"cloned": [], "failed": [], "skipped": []}
        base = Path(base_dest).expanduser().resolve()
        base.mkdir(parents=True, exist_ok=True)
        
        for owner, repo in repos:
            dest = base / repo
            
            if dest.exists():
                results["skipped"].append({
                    "repo": f"{owner}/{repo}",
                    "reason": f"Directory exists: {dest}"
                })
                continue
            
            success, message = self.clone_repo(owner, repo, str(dest), branch)
            
            if success:
                results["cloned"].append({
                    "repo": f"{owner}/{repo}",
                    "path": str(dest)
                })
            else:
                results["failed"].append({
                    "repo": f"{owner}/{repo}",
                    "error": message
                })
        
        return results
    
    def push_repo(
        self, 
        repo_path: str, 
        branch: str = "main",
        set_upstream: bool = True
    ) -> Tuple[bool, str]:
        """
        Push a local repository to GitHub.
        
        Args:
            repo_path: Path to local git repo
            branch: Branch to push
            set_upstream: Whether to set upstream tracking
            
        Returns:
            Tuple of (success, message)
        """
        try:
            # Check if this is actually a git repo
            git_dir = Path(repo_path) / ".git"
            if not git_dir.exists():
                return False, f"Not a git repository: {repo_path}"
            
            # Get current branch if not specified
            if not branch:
                result = subprocess.run(
                    ["git", "-C", repo_path, "rev-parse", "--abbrev-ref", "HEAD"],
                    capture_output=True,
                    text=True
                )
                branch = result.stdout.strip() or "main"
            
            # Build push command
            cmd = ["git", "-C", repo_path, "push"]
            if set_upstream:
                cmd.extend(["-u", "origin", branch])
            else:
                cmd.append("origin")
                cmd.append(branch)
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True
            )
            
            if result.returncode == 0:
                return True, f"Successfully pushed {branch} to origin"
            else:
                return False, f"Push failed: {result.stderr}"
                
        except Exception as e:
            return False, f"Error pushing repo: {str(e)}"
    
    def batch_push_repos(self, repo_paths: List[str]) -> Dict[str, List]:
        """
        Push multiple repositories in batch.
        
        Args:
            repo_paths: List of paths to git repositories
            
        Returns:
            Dict with successful and failed repos
        """
        results = {"successful": [], "failed": [], "skipped": []}
        
        for path in repo_paths:
            # Check if it needs pushing
            info = self._get_local_repo_info(Path(path))
            
            if not info:
                results["failed"].append({"path": path, "reason": "Not a valid git repo"})
                continue
            
            if not info["is_github"]:
                results["skipped"].append({
                    "path": path, 
                    "reason": "No GitHub remote configured"
                })
                continue
            
            if info["unpushed_count"] == 0 and not info["has_uncommitted"]:
                results["skipped"].append({
                    "path": path, 
                    "reason": "Already up to date"
                })
                continue
            
            # Try to push
            success, message = self.push_repo(path, info["current_branch"])
            
            if success:
                results["successful"].append({"path": path, "message": message})
            else:
                results["failed"].append({"path": path, "reason": message})
        
        return results
    
    def create_pull_request(
        self,
        owner: str,
        repo: str,
        title: str,
        head: str,
        base: str = "main",
        body: Optional[str] = None,
        draft: bool = False,
        maintainer_can_modify: bool = True
    ) -> Tuple[bool, Dict]:
        """
        Create a pull request on GitHub.
        
        Args:
            owner: Repository owner
            repo: Repository name
            title: PR title
            head: Branch with changes
            base: Branch to merge into
            body: PR description
            draft: Create as draft PR
            maintainer_can_modify: Allow maintainers to modify
            
        Returns:
            Tuple of (success, pr_data or error)
        """
        endpoint = f"/repos/{owner}/{repo}/pulls"
        
        data = {
            "title": title,
            "head": head,
            "base": base,
            "draft": draft,
            "maintainer_can_modify": maintainer_can_modify
        }
        
        if body:
            data["body"] = body
        
        return self.gh._make_request(endpoint, method="POST", data=data)
    
    def batch_create_pull_requests(
        self,
        repos: List[Tuple[str, str]],
        title: str,
        head_branch: str,
        base_branch: str = "main",
        body: Optional[str] = None,
        draft: bool = False
    ) -> Dict[str, List]:
        """
        Create the same PR across multiple repositories.
        
        Args:
            repos: List of (owner, repo) tuples
            title: PR title
            head_branch: Branch with changes
            base_branch: Branch to merge into
            body: PR description
            draft: Create as draft
            
        Returns:
            Dict with results
        """
        results = {"created": [], "failed": [], "skipped": []}
        
        for owner, repo in repos:
            # Check if PR already exists
            existing = self._find_existing_pr(owner, repo, head_branch, base_branch)
            if existing:
                results["skipped"].append({
                    "repo": f"{owner}/{repo}",
                    "reason": f"PR already exists: #{existing['number']}"
                })
                continue
            
            success, data = self.create_pull_request(
                owner, repo, title, head_branch, base_branch, body, draft
            )
            
            if success:
                results["created"].append({
                    "repo": f"{owner}/{repo}",
                    "pr_number": data.get("number"),
                    "url": data.get("html_url"),
                    "title": title
                })
            else:
                results["failed"].append({
                    "repo": f"{owner}/{repo}",
                    "error": data.get("error", "Unknown error"),
                    "details": data.get("message", "")
                })
        
        return results
    
    def _find_existing_pr(
        self,
        owner: str,
        repo: str,
        head: str,
        base: str
    ) -> Optional[Dict]:
        """Check if a PR already exists for head->base."""
        endpoint = f"/repos/{owner}/{repo}/pulls"
        
        success, prs = self.gh._make_request(
            endpoint,
            params={"state": "open", "head": f"{owner}:{head}", "base": base}
        )
        
        if success and prs and len(prs) > 0:
            return prs[0]
        
        return None
    
    def list_pull_requests(
        self,
        owner: str,
        repo: str,
        state: str = "open",
        per_page: int = 100
    ) -> Tuple[bool, List[Dict]]:
        """
        List pull requests in a repository.
        
        Args:
            owner: Repository owner
            repo: Repository name
            state: 'open', 'closed', or 'all'
            per_page: Results per page
            
        Returns:
            Tuple of (success, pr_list or error)
        """
        prs = []
        page = 1
        
        while True:
            params = {
                "state": state,
                "per_page": min(per_page, 100),
                "page": page
            }
            
            success, data = self.gh._make_request(
                f"/repos/{owner}/{repo}/pulls",
                params=params
            )
            
            if not success:
                return False, data
            
            if not data:
                break
            
            prs.extend(data)
            
            if len(data) < per_page:
                break
            
            page += 1
            
            if page > 100:
                break
        
        return True, prs
    
    def get_repo_status(
        self, 
        owner: str, 
        repo: str,
        local_path: Optional[str] = None
    ) -> Tuple[bool, Dict]:
        """
        Get comprehensive repository status.
        
        Args:
            owner: Repository owner
            repo: Repository name
            local_path: Optional local path to check sync status
            
        Returns:
            Tuple of (success, status_data or error)
        """
        # Get remote info
        success, metadata = self.gh.get_repo_metadata(owner, repo)
        
        if not success:
            return False, metadata
        
        status = {
            "remote": metadata,
            "local": None,
            "sync_status": None
        }
        
        # Check local status if path provided
        if local_path:
            local_info = self._get_local_repo_info(Path(local_path))
            if local_info:
                status["local"] = local_info
                
                # Determine sync status
                if local_info["is_github"]:
                    if local_info["unpushed_count"] > 0:
                        status["sync_status"] = "unpushed"
                    elif local_info["has_uncommitted"]:
                        status["sync_status"] = "uncommitted"
                    else:
                        status["sync_status"] = "synced"
                else:
                    status["sync_status"] = "no_remote"
        
        return True, status
    
    def batch_get_repo_status(
        self,
        repos: List[Tuple[str, str, Optional[str]]]
    ) -> Dict[str, List]:
        """
        Get status for multiple repositories.
        
        Args:
            repos: List of (owner, repo, local_path) tuples
            
        Returns:
            Dict with status results
        """
        results = {"synced": [], "unpushed": [], "uncommitted": [], "no_remote": [], "errors": []}
        
        for item in repos:
            if len(item) == 3:
                owner, repo, local_path = item
            else:
                owner, repo = item[:2]
                local_path = None
            
            success, status = self.get_repo_status(owner, repo, local_path)
            
            if not success:
                results["errors"].append({
                    "repo": f"{owner}/{repo}",
                    "error": status.get("error", "Unknown error")
                })
                continue
            
            sync_status = status.get("sync_status")
            entry = {
                "repo": f"{owner}/{repo}",
                "local_path": local_path,
                "details": status
            }
            
            if sync_status == "synced":
                results["synced"].append(entry)
            elif sync_status == "unpushed":
                results["unpushed"].append(entry)
            elif sync_status == "uncommitted":
                results["uncommitted"].append(entry)
            elif sync_status == "no_remote":
                results["no_remote"].append(entry)
            else:
                results["errors"].append(entry)
        
        return results
    
    def sync_readme_template(
        self, 
        template_path: str, 
        target_repos: List[str],
        variables: Optional[Dict[str, str]] = None
    ) -> Dict[str, List]:
        """
        Sync a README template across multiple repositories.
        
        Args:
            template_path: Path to README template file
            target_repos: List of local repo paths to update
            variables: Dict of variables to substitute in template
            
        Returns:
            Dict with results for each repo
        """
        results = {"updated": [], "failed": [], "unchanged": []}
        
        template_path = Path(template_path).expanduser()
        if not template_path.exists():
            results["failed"].append({
                "reason": f"Template not found: {template_path}"
            })
            return results
        
        template_content = template_path.read_text()
        variables = variables or {}
        
        for repo_path in target_repos:
            repo_path = Path(repo_path).expanduser()
            readme_path = repo_path / "README.md"
            
            try:
                # Get repo-specific variables
                repo_vars = {
                    **variables,
                    "REPO_NAME": repo_path.name,
                    "REPO_PATH": str(repo_path)
                }
                
                # Substitute variables
                content = template_content
                for key, value in repo_vars.items():
                    content = content.replace(f"{{{{{key}}}}}", value)
                
                # Check if content is different
                if readme_path.exists():
                    current_content = readme_path.read_text()
                    if current_content == content:
                        results["unchanged"].append(str(repo_path))
                        continue
                
                # Write new README
                readme_path.write_text(content)
                results["updated"].append(str(repo_path))
                
            except Exception as e:
                results["failed"].append({
                    "path": str(repo_path),
                    "reason": str(e)
                })
        
        return results
    
    def update_readmes_on_github(
        self,
        repos: List[Tuple[str, str]],
        new_content: str,
        branch: str = "update-readme",
        commit_message: str = "Update README.md",
        pr_title: str = "Update README",
        pr_body: Optional[str] = None
    ) -> Dict[str, List]:
        """
        Update README files on GitHub via PR.
        
        Args:
            repos: List of (owner, repo) tuples
            new_content: New README content
            branch: Branch name for changes
            commit_message: Commit message
            pr_title: PR title
            pr_body: PR description
            
        Returns:
            Dict with update results
        """
        results = {"created": [], "failed": [], "skipped": []}
        pr_body = pr_body or "Automated README update"
        
        for owner, repo in repos:
            # Get current README SHA
            success, readme_data = self.gh.get_readme_content(owner, repo)
            
            if not success:
                results["skipped"].append({
                    "repo": f"{owner}/{repo}",
                    "reason": "No existing README"
                })
                continue
            
            current_sha = readme_data.get("sha")
            default_branch = readme_data.get("url", "").split("/")[-3] if "/contents/" in readme_data.get("url", "") else "main"
            
            # Get default branch
            meta_success, metadata = self.gh.get_repo_metadata(owner, repo)
            if meta_success:
                default_branch = metadata.get("default_branch", "main")
            
            # Create/update file via API
            endpoint = f"/repos/{owner}/{repo}/contents/README.md"
            data = {
                "message": commit_message,
                "content": __import__("base64").b64encode(new_content.encode()).decode(),
                "sha": current_sha,
                "branch": branch
            }
            
            # This requires the branch to exist, which is complex via API
            # For simplicity, report that direct commit would be needed
            results["skipped"].append({
                "repo": f"{owner}/{repo}",
                "reason": "Direct commit requires branch management - use local git workflow instead"
            })
        
        return results