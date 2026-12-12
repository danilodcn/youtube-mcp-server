"""OAuth 2.0 authentication for YouTube APIs.

Users must provide their own client_secret.json from their Google Cloud project.
On first use, a browser-based OAuth consent flow runs and stores the token locally.
"""

import os
import sys
from contextlib import redirect_stdout
from contextvars import ContextVar
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from youtube_mcp.accounts import ChannelResolutionError, ChannelStore

READONLY_SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/yt-analytics-monetary.readonly",
]
WRITE_GROUP_SCOPES = {
    "publishing": [
        "https://www.googleapis.com/auth/youtube",
        "https://www.googleapis.com/auth/youtube.upload",
    ],
    "playlists": ["https://www.googleapis.com/auth/youtube"],
    "comments": ["https://www.googleapis.com/auth/youtube"],
    "reporting": [],
}
VALID_WRITE_GROUPS = frozenset(WRITE_GROUP_SCOPES)
SCOPES = READONLY_SCOPES
current_channel: ContextVar[str | None] = ContextVar("current_channel", default=None)
in_mcp_call: ContextVar[bool] = ContextVar("in_mcp_call", default=False)


def parse_write_groups(raw: str | list[str] | tuple[str, ...] | None) -> list[str]:
    """Normalize write groups and reject names outside the supported set."""
    if raw is None:
        return []
    if isinstance(raw, str):
        groups = raw.split(",")
    else:
        groups = [group for value in raw for group in value.split(",")]
    normalized = [group.strip().lower() for group in groups if group.strip()]
    if "all" in normalized:
        if len(normalized) != 1:
            raise ValueError("'all' cannot be combined with other write groups")
        return ["all"]
    invalid = set(normalized) - VALID_WRITE_GROUPS
    if invalid:
        raise ValueError(f"Invalid write group(s): {', '.join(sorted(invalid))}")
    return list(dict.fromkeys(normalized))


def resolve_scopes(write_groups: str | list[str] | tuple[str, ...] | None) -> list[str]:
    """Return readonly scopes plus the scopes needed by selected write groups."""
    groups = parse_write_groups(write_groups)
    if groups == ["all"]:
        extra_scopes = sorted(
            {scope for scopes in WRITE_GROUP_SCOPES.values() for scope in scopes}
        )
    else:
        extra_scopes = list(
            dict.fromkeys(
                scope
                for group in groups
                for scope in WRITE_GROUP_SCOPES[group]
            )
        )
    return READONLY_SCOPES + extra_scopes

DEFAULT_CONFIG_DIR = Path.home() / ".youtube-mcp"
TOKEN_FILE = "token.json"


class AuthError(Exception):
    pass


class YouTubeAuth:
    """Manages OAuth 2.0 credentials and builds API service clients."""

    def __init__(
        self,
        client_secret_path: str | Path | None = None,
        config_dir: str | Path | None = None,
        api_key: str | None = None,
        write_groups: str | list[str] | tuple[str, ...] | None = None,
    ):
        self.config_dir = Path(config_dir) if config_dir else DEFAULT_CONFIG_DIR
        self.write_groups = parse_write_groups(write_groups)
        self.scopes = resolve_scopes(self.write_groups)
        self.token_path = self.config_dir / TOKEN_FILE
        self._credentials: Credentials | None = None
        self._credentials_by_channel: dict[str, Credentials] = {}
        self.channel_store = ChannelStore(self.config_dir)

        # Resolve client_secret.json path
        if client_secret_path:
            self.client_secret_path = Path(client_secret_path)
        else:
            env_path = os.environ.get("YOUTUBE_MCP_CLIENT_SECRET")
            if env_path:
                self.client_secret_path = Path(env_path)
            else:
                self.client_secret_path = self.config_dir / "client_secret.json"

        # API key fallback for public-only operations
        self.api_key = api_key or os.environ.get("YOUTUBE_API_KEY")

    def _active_account(self) -> dict | None:
        selected = current_channel.get()
        if selected is None:
            try:
                return self.channel_store.resolve()
            except ChannelResolutionError:
                return None
        return self.channel_store.resolve(selected)

    def _active_token_path(self) -> Path:
        account = self._active_account()
        if account is None:
            return self.token_path
        if account.get("legacy"):
            return Path(account["token_path"])
        return self.config_dir / "channels" / account["channel_id"] / TOKEN_FILE

    def _load_token(self) -> Credentials | None:
        """Load saved credentials for the active channel or legacy token."""
        token_path = self._active_token_path()
        if not token_path.exists():
            return None
        try:
            # Deliberately omit `scopes=SCOPES` here: passing a non-None
            # scopes argument makes from_authorized_user_info() ignore the
            # file's own "scopes" field entirely (it only falls back to the
            # file when scopes is None), which would make creds.scopes always
            # report today's SCOPES regardless of what was actually granted.
            creds = Credentials.from_authorized_user_file(str(token_path))
            return creds
        except Exception:
            return None

    def _save_token(self, creds: Credentials):
        """Save credentials for the active channel or legacy account."""
        token_path = self._active_token_path()
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json())

    def _has_required_scopes(self, creds: Credentials | None) -> bool:
        """Return True if the cached credential covers every scope in SCOPES.

        google-auth's `creds.valid` only reflects token expiry, not scope
        coverage. When SCOPES is expanded, a previously saved token still
        reports valid but will 403 on any newly-required API. We must detect
        the mismatch and drop back to the OAuth flow.
        """
        if creds is None:
            return False
        granted = set(creds.scopes or [])
        return set(self.scopes).issubset(granted)

    def require_write_group(self, group: str):
        """Raise AuthError when the cached credential lacks a group's scopes."""
        groups = parse_write_groups(group)
        if len(groups) != 1:
            raise ValueError("Exactly one write group is required")
        selected_group = groups[0]
        if selected_group == "all":
            required_scopes = resolve_scopes(["all"])[len(READONLY_SCOPES) :]
        else:
            required_scopes = WRITE_GROUP_SCOPES[selected_group]
        selected_channel = current_channel.get()
        if selected_channel is not None:
            account = self.channel_store.resolve(selected_channel)
            creds = self._credentials_by_channel.get(account["channel_id"])
            if creds is None:
                creds = self._load_token()
        else:
            creds = self._credentials or self._load_token()
        granted_scopes = set(creds.scopes or []) if creds is not None else set()
        missing_scopes = sorted(set(required_scopes) - granted_scopes)
        if missing_scopes:
            missing = ", ".join(missing_scopes)
            raise AuthError(
                f"Write group '{selected_group}' requires missing scope(s): {missing}. "
                "Run login with the requested write groups to grant them."
            )

    def _invalidate_token_file(self):
        """Remove stale token so a fresh OAuth flow can overwrite it."""
        try:
            self._active_token_path().unlink(missing_ok=True)
        except OSError:
            pass

    def authenticate(self) -> Credentials:
        """Get valid credentials, running OAuth flow if needed.

        Returns valid credentials. Raises AuthError if client_secret.json
        is missing or the flow fails.
        """
        creds = self._load_token()

        if creds and creds.valid and self._has_required_scopes(creds):
            self._credentials = creds
            return creds

        if creds and creds.expired and creds.refresh_token and self._has_required_scopes(creds):
            try:
                creds.refresh(Request())
                self._save_token(creds)
                self._credentials = creds
                return creds
            except Exception:
                # Refresh failed, need to re-auth
                pass

        # Calls made inside an MCP tool or with a channel context must never launch
        # a browser or delete the channel's token file on disk.
        if in_mcp_call.get() or current_channel.get() is not None:
            raise AuthError(
                "The channel token is expired or unavailable. "
                "Run youtube-studio-mcp login to authenticate again."
            )

        # Either no token, expired without refresh, or scopes insufficient.
        # Drop the stale token so we do not keep reusing it.
        if creds is not None and not self._has_required_scopes(creds):
            self._invalidate_token_file()

        # Need to run the OAuth flow
        if not self.client_secret_path.exists():
            raise AuthError(
                f"client_secret.json not found at {self.client_secret_path}. "
                f"Download it from your Google Cloud Console "
                f"(APIs & Services > Credentials > OAuth 2.0 Client IDs) "
                f"and place it at this path, or set YOUTUBE_MCP_CLIENT_SECRET env var."
            )

        try:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(self.client_secret_path), self.scopes
            )
            creds = flow.run_local_server(port=0)
            self._save_token(creds)
            self._credentials = creds
            return creds
        except Exception as e:
            raise AuthError(f"OAuth flow failed: {e}") from e

    def login_channel(
        self, write_groups: str | list[str] | tuple[str, ...] | None = None
    ) -> dict:
        """Run OAuth explicitly and save credentials under the authorized channel."""
        groups = parse_write_groups(write_groups)
        scopes = resolve_scopes(groups)
        if not self.client_secret_path.exists():
            raise AuthError(f"client_secret.json not found at {self.client_secret_path}.")
        try:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(self.client_secret_path), scopes
            )
            with redirect_stdout(sys.stderr):
                credentials = flow.run_local_server(port=0, timeout_seconds=300)
            youtube = build("youtube", "v3", credentials=credentials)
            response = youtube.channels().list(part="snippet", mine=True).execute()
            items = response.get("items", [])
            if not items:
                raise AuthError("No YouTube channel was returned for this account.")
            item = items[0]
            snippet = item.get("snippet", {})
            return self.channel_store.save_channel(
                item["id"],
                snippet.get("title", item["id"]),
                snippet.get("customUrl") or snippet.get("handle"),
                credentials.to_json(),
                groups,
            )
        except AuthError:
            raise
        except Exception as error:
            raise AuthError(f"OAuth flow failed: {error}") from error

    @property
    def credentials(self) -> Credentials:
        """Get current credentials, authenticating if needed."""
        account = self._active_account()
        key = account["channel_id"] if account and account.get("channel_id") else "legacy"
        cached = self._credentials_by_channel.get(key)
        if cached and cached.valid:
            return cached
        credentials = self.authenticate()
        self._credentials_by_channel[key] = credentials
        self._credentials = credentials
        return credentials

    def build_youtube_service(self):
        """Build a YouTube Data API v3 service client."""
        return build("youtube", "v3", credentials=self.credentials)

    def build_youtube_analytics_service(self):
        """Build a YouTube Analytics API service client."""
        return build("youtubeAnalytics", "v2", credentials=self.credentials)

    def build_youtube_reporting_service(self):
        """Build a YouTube Reporting API service client."""
        return build("youtubereporting", "v1", credentials=self.credentials)

    def build_public_youtube_service(self):
        """Build a YouTube Data API client using API key only (public data)."""
        if not self.api_key:
            raise AuthError(
                "No API key available. Set YOUTUBE_API_KEY env var for public-only access."
            )
        return build("youtube", "v3", developerKey=self.api_key)

    def status(self) -> dict:
        """Return current auth status."""
        creds = self._load_token()
        if creds and creds.valid:
            return {
                "authenticated": True,
                "scopes": creds.scopes or [],
                "token_path": str(self.token_path),
                "expired": False,
            }
        if creds and creds.expired:
            return {
                "authenticated": False,
                "expired": True,
                "has_refresh_token": bool(creds.refresh_token),
                "token_path": str(self.token_path),
            }
        return {
            "authenticated": False,
            "token_exists": self.token_path.exists(),
            "client_secret_exists": self.client_secret_path.exists(),
            "client_secret_path": str(self.client_secret_path),
        }
