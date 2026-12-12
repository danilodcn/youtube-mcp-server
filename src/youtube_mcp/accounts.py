"""Local storage and lookup for authenticated YouTube channels."""

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


class ChannelResolutionError(ValueError):
    """Raised when a channel cannot be selected unambiguously."""


class ChannelStore:
    """Manage per-channel token and metadata files under the config directory."""

    def __init__(self, config_dir: str | Path):
        self.config_dir = Path(config_dir)
        self.channels_dir = self.config_dir / "channels"
        self.legacy_token_path = self.config_dir / "token.json"

    def save_channel(
        self,
        channel_id: str,
        title: str,
        handle: str | None,
        token: str | dict,
        write_groups: list[str] | None = None,
    ) -> dict:
        """Persist a channel token and its identifying metadata."""
        channel_dir = self.channels_dir / channel_id
        channel_dir.mkdir(parents=True, exist_ok=True)
        token_contents = token if isinstance(token, str) else json.dumps(token)
        (channel_dir / "token.json").write_text(token_contents)
        metadata = {
            "channel_id": channel_id,
            "title": title,
            "handle": handle,
            "write_groups": write_groups or [],
        }
        (channel_dir / "meta.json").write_text(json.dumps(metadata, indent=2))
        return {**metadata, "status": self._token_status(channel_dir / "token.json")}

    def list_channels(self) -> list[dict]:
        """Return local channel metadata, token status, and granted groups."""
        if not self.channels_dir.exists():
            return []
        channels = []
        for channel_dir in sorted(self.channels_dir.iterdir()):
            metadata_path = channel_dir / "meta.json"
            token_path = channel_dir / "token.json"
            if not metadata_path.is_file() or not token_path.is_file():
                continue
            try:
                metadata = json.loads(metadata_path.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            metadata["status"] = self._token_status(token_path)
            metadata.setdefault("write_groups", [])
            channels.append(metadata)
        return channels

    def resolve(self, channel: str | None = None) -> dict:
        """Resolve a channel alias, a sole configured channel, or legacy token."""
        channels = self.list_channels()
        if channel is None:
            if len(channels) == 1:
                return channels[0]
            if len(channels) > 1:
                names = ", ".join(
                    f"{item['title']} ({item['channel_id']})" for item in channels
                )
                raise ChannelResolutionError(
                    f"Select a channel. Available channels: {names}"
                )
            if self.legacy_token_path.is_file():
                return {
                    "channel_id": None,
                    "title": "Legacy channel",
                    "handle": None,
                    "token_path": str(self.legacy_token_path),
                    "legacy": True,
                }
            raise ChannelResolutionError(
                "No channel is configured. Run youtube-studio-mcp login."
            )

        normalized = channel.removeprefix("@").casefold()
        for item in channels:
            aliases = {item["channel_id"], item.get("title", "")}
            handle = item.get("handle")
            if handle:
                aliases.add(handle.removeprefix("@").casefold())
            if any(
                alias and alias.removeprefix("@").casefold() == normalized
                for alias in aliases
            ):
                return item
        raise ChannelResolutionError(f"Channel not found: {channel}")

    def remove(self, channel: str) -> dict:
        """Remove a configured channel by ID, title, or handle."""
        item = self.resolve(channel)
        if item.get("legacy"):
            self.legacy_token_path.unlink(missing_ok=True)
            return item
        shutil.rmtree(self.channels_dir / item["channel_id"])
        return item

    @staticmethod
    def _token_status(token_path: Path) -> str:
        try:
            token = json.loads(token_path.read_text())
        except (OSError, json.JSONDecodeError):
            return "expired"
        expiry = token.get("expiry")
        if not expiry:
            return "valid"
        try:
            expiration = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
        except (AttributeError, ValueError):
            return "expired"
        if expiration.tzinfo is None:
            expiration = expiration.replace(tzinfo=timezone.utc)
        return "valid" if expiration > datetime.now(timezone.utc) else "expired"
