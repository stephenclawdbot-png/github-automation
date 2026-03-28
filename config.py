"""Configuration and authentication settings for GitHub Automation CLI."""
import os
from typing import Optional


class Config:
    """Configuration class for GitHub API access."""
    
    GITHUB_API_BASE_URL = "https://api.github.com"
    GITHUB_TOKEN: Optional[str] = None
    DEFAULT_PER_PAGE = 100
    
    @classmethod
    def load_from_env(cls) -> None:
        """Load configuration from environment variables."""
        cls.GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
        if not cls.GITHUB_TOKEN:
            raise ValueError(
                "GITHUB_TOKEN environment variable is required. "
                "Set it with: export GITHUB_TOKEN='your_token_here'"
            )
    
    @classmethod
    def get_headers(cls) -> dict:
        """Get HTTP headers for GitHub API requests."""
        if not cls.GITHUB_TOKEN:
            cls.load_from_env()
        
        return {
            "Authorization": f"token {cls.GITHUB_TOKEN}",
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "GitHub-Automation-CLI/1.0"
        }
    
    @classmethod
    def get_auth(cls) -> tuple:
        """Get authentication tuple for requests."""
        if not cls.GITHUB_TOKEN:
            cls.load_from_env()
        
        return (cls.GITHUB_TOKEN, "x-oauth-basic")
