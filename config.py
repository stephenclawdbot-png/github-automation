"""Configuration and authentication settings for GitHub Automation CLI."""
import os
from typing import Optional, Dict, Any


class Config:
    """Configuration class for GitHub API access."""
    
    GITHUB_API_BASE_URL = "https://api.github.com"
    GITHUB_TOKEN: Optional[str] = None
    DEFAULT_PER_PAGE = 100
    
    # Config file defaults
    DEFAULT_CONFIG_PATHS = [
        ".gh-auto.yaml",
        ".gh-auto.yml",
        "~/.gh-auto.yaml",
        "~/.gh-auto.yml",
        "gh-auto-config.yaml",
        "gh-auto-config.yml",
        "~/.config/gh-auto/config.yaml",
    ]
    
    _config_cache: Optional[Dict[str, Any]] = None
    
    @classmethod
    def load_from_env(cls) -> None:
        """Load configuration from environment variables."""
        cls.GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
        if not cls.GITHUB_TOKEN:
            raise ValueError(
                "GITHUB_TOKEN environment variable is required.\n"
                "Set it with: export GITHUB_TOKEN='your_token_here'\n"
                "Get a token at: https://github.com/settings/tokens"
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
    
    @classmethod
    def load_yaml_config(cls, path: Optional[str] = None) -> Dict[str, Any]:
        """
        Load configuration from YAML file.
        
        Args:
            path: Path to config file (optional, searches default locations)
            
        Returns:
            Config dictionary
        """
        if cls._config_cache is not None and path is None:
            return cls._config_cache
        
        import yaml
        
        # Determine config files to check
        if path:
            config_files = [path]
        else:
            config_files = cls.DEFAULT_CONFIG_PATHS
        
        for config_path in config_files:
            full_path = os.path.expanduser(config_path)
            if os.path.exists(full_path):
                try:
                    with open(full_path, 'r') as f:
                        cls._config_cache = yaml.safe_load(f) or {}
                    return cls._config_cache
                except Exception:
                    continue
        
        return {}
    
    @classmethod
    def find_config_file(cls) -> Optional[str]:
        """Find an existing config file."""
        for config_path in cls.DEFAULT_CONFIG_PATHS:
            full_path = os.path.expanduser(config_path)
            if os.path.exists(full_path):
                return full_path
        return None
    
    @classmethod
    def clear_cache(cls) -> None:
        """Clear the cached config."""
        cls._config_cache = None