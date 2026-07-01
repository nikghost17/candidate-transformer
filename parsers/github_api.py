import requests
import os
from typing import List, Dict, Any
from urllib.parse import urlparse

class GitHubAPIParser:
    """
    Extracts candidate data from a GitHub profile URL using the public REST API.
    Fetches basic profile info and aggregates programming languages from public repos.
    """

    def __init__(self, profile_url: str, api_token: str = None):
        self.profile_url = profile_url
        self.username = self._extract_username(profile_url)
        self.headers = {"Accept": "application/vnd.github.v3+json"}
        
        # Using a token drastically increases your API rate limit (from 60 to 5000 requests/hr)
        if api_token:
            self.headers["Authorization"] = f"token {api_token}"

    def _extract_username(self, url: str) -> str:
        """Extracts the username from a URL like 'https://github.com/username'."""
        path = urlparse(url).path
        return path.strip("/").split("/")[0]

    def parse(self) -> List[Dict[str, Any]]:
        """
        Fetches the user data and repo languages, returning a standardized raw dictionary.
        Returns a list to maintain a consistent interface with the CSV parser.
        """
        if not self.username:
            print(f"[GitHub Parser] Error: Could not extract username from {self.profile_url}")
            return []

        user_url = f"https://api.github.com/users/{self.username}"
        repos_url = f"https://api.github.com/users/{self.username}/repos"

        try:
            # 1. Fetch Profile Data
            user_response = requests.get(user_url, headers=self.headers, timeout=10)
            
            # Robustness: Handle API errors gracefully
            if user_response.status_code == 404:
                print(f"[GitHub Parser] Warning: User '{self.username}' not found.")
                return []
            if user_response.status_code in (403, 429):
                print(f"[GitHub Parser] Warning: API Rate Limit hit for '{self.username}'.")
                return []
            
            user_response.raise_for_status()
            user_data = user_response.json()

            # 2. Fetch Repositories to extract Languages (Skills)
            languages = set()
            try:
                # We'll just grab the first page (up to 30 repos) to keep it fast
                repos_response = requests.get(repos_url, headers=self.headers, timeout=10)
                if repos_response.status_code == 200:
                    for repo in repos_response.json():
                        lang = repo.get("language")
                        if lang:
                            languages.add(lang)
            except requests.RequestException:
                print(f"[GitHub Parser] Warning: Could not fetch repos for '{self.username}'.")

            # 3. Compile the raw dictionary
            raw_extracted_data = {
                "name": user_data.get("name"),
                "login": user_data.get("login"),
                "email": user_data.get("email"),
                "bio": user_data.get("bio"),
                "location": user_data.get("location"),
                "blog": user_data.get("blog"),
                "github_url": user_data.get("html_url"),
                "public_repos": user_data.get("public_repos"),
                "languages": list(languages)
            }

            print(f"[GitHub Parser] Successfully extracted data for '{self.username}': {raw_extracted_data}")
            
            # 4. Attach Provenance
            record_payload = {
                "source_type": "unstructured",
                "source_name": "github_api",
                "file_name": self.profile_url,
                "raw_data": raw_extracted_data
            }

            return [record_payload]

        except requests.RequestException as e:
            print(f"[GitHub Parser] Error fetching data for '{self.username}': {e}")
            return []

# --- Local Testing Block ---
if __name__ == "__main__":
    # Test with a known public profile (e.g., the creator of Linux)
    test_url = "https://github.com/nikghost17"
    
    # If you have a GitHub Personal Access Token, set it as an environment variable
    token = os.environ.get("GITHUB_TOKEN") 
    
    parser = GitHubAPIParser(test_url, api_token=token)
    results = parser.parse()
    
    import json
    print(json.dumps(results, indent=2))