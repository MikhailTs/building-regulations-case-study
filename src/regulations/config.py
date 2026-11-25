"""Shared local runtime configuration; loading settings has no filesystem effects."""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    http_base_url: str = "http://127.0.0.1:8000"

    def __post_init__(self) -> None:
        url = urlsplit(self.http_base_url)
        if (url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost")
                or url.username is not None or url.password is not None
                or url.path not in ("", "/") or "?" in self.http_base_url or "#" in self.http_base_url
                or (url.port is not None and not 1 <= url.port <= 65535)):
            raise ValueError("REGULATIONS_HTTP_BASE_URL must be a local HTTP origin, for example http://127.0.0.1:8000.")
        origin = f"http://{url.hostname}"
        if url.port is not None:
            origin += f":{url.port}"
        object.__setattr__(self, "http_base_url", origin)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            Path(os.environ.get("REGULATIONS_DATA_DIR", ".data")).resolve(),
            os.environ.get("REGULATIONS_HTTP_BASE_URL", "http://127.0.0.1:8000"),
        )

    @property
    def database_path(self) -> Path:
        return self.data_dir / "regulations.sqlite3"

    @property
    def originals_dir(self) -> Path:
        return self.data_dir / "originals"
