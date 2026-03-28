"""Repository synchronization operations."""
import os
import subprocess
import re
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
