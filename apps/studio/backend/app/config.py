from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[4]
APP_DIR = PROJECT_ROOT / "apps" / "studio"
DATA_DIR = APP_DIR / "backend" / "data"
FRONTEND_DIST = APP_DIR / "frontend" / "dist"
BACKUPS_DIR = PROJECT_ROOT / "backups"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
ENV_FILE = PROJECT_ROOT / ".env"


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


load_env(ENV_FILE)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    app_name: str = "OracleDock Studio Console"
    version: str = "1.0.0"
    host: str = "127.0.0.1"
    port: int = 8090

    container_name: str = os.environ.get("ORACLEDOCK_CONTAINER", "oracledock-oracle")
    volume_name: str = os.environ.get("ORACLEDOCK_VOLUME", "oracledock_oracle_data")
    compose_service: str = os.environ.get("ORACLEDOCK_SERVICE", "oracle-free")

    oracle_host: str = os.environ.get("ORACLE_HOST", "127.0.0.1")
    oracle_port: int = _int("ORACLE_PORT", 1521)
    oracle_service: str = os.environ.get("ORACLE_SERVICE", "FREEPDB1")
    schema: str = os.environ.get("DEMO_SCHEMA", "ORACLEDOCK_DEMO")
    password: str = field(
        default_factory=lambda: os.environ.get("DEMO_SCHEMA_PASSWORD", ""),
        repr=False,
    )

    data_dir: Path = DATA_DIR
    backups_dir: Path = BACKUPS_DIR
    backup_min_free_gb: float = _float("ORACLEDOCK_BACKUP_MIN_FREE_GB", 1.0)
    backup_trash: bool = os.environ.get("ORACLEDOCK_BACKUP_TRASH", "1") not in {
        "0",
        "false",
        "no",
    }
    backup_trash_days: int = _int("ORACLEDOCK_BACKUP_TRASH_DAYS", 7)
    notify_webhook: str = os.environ.get("ORACLEDOCK_NOTIFY_WEBHOOK", "")
    backup_copy_dir: str = os.environ.get("ORACLEDOCK_BACKUP_COPY_DIR", "")
    monitor_enabled: bool = os.environ.get("ORACLEDOCK_MONITOR", "1") not in {
        "0",
        "false",
        "no",
    }
    monitor_schema: str = os.environ.get("MONITOR_SCHEMA", "ORACLEDOCK_MONITOR")
    monitor_password: str = field(
        default_factory=lambda: os.environ.get("MONITOR_SCHEMA_PASSWORD", ""),
        repr=False,
    )

    # Console authentication. The password is stored as a scrypt hash in .env
    # whenever possible; the plaintext form is accepted for local development.
    admin_user: str = os.environ.get("STUDIO_ADMIN_USER", "admin")
    admin_password: str = field(
        default_factory=lambda: os.environ.get("STUDIO_ADMIN_PASSWORD", ""),
        repr=False,
    )
    admin_password_hash: str = field(
        default_factory=lambda: os.environ.get("STUDIO_ADMIN_PASSWORD_HASH", ""),
        repr=False,
    )
    session_ttl_hours: int = _int("STUDIO_SESSION_HOURS", 12)
    session_cookie_secure: bool = os.environ.get(
        "STUDIO_COOKIE_SECURE", "0"
    ).lower() in {"1", "true", "yes"}
    login_max_attempts: int = _int("STUDIO_LOGIN_MAX_ATTEMPTS", 8)
    login_window_seconds: int = _int("STUDIO_LOGIN_WINDOW_SECONDS", 300)
    scripts_dir: Path = SCRIPTS_DIR
    project_root: Path = PROJECT_ROOT
    frontend_dist: Path = FRONTEND_DIST

    @property
    def dsn(self) -> str:
        return f"{self.oracle_host}:{self.oracle_port}/{self.oracle_service}"


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
