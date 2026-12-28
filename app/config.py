import os
from datetime import timedelta


def _env_bool(key: str, default: bool = False) -> bool:
    return os.getenv(key, str(default)).strip().lower() in ("true", "1", "yes", "on")


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except ValueError:
        return default


class Config:
    ENV = os.getenv("FLASK_ENV", "development")
    SECRET_KEY = os.getenv("SECRET_KEY", "super-secret-default-key")
    ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin")

    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///cortex.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_recycle": 1800,
        "pool_pre_ping": True,
    }
    JENKINS_URL = os.getenv("JENKINS_URL", "http://localhost:8080")
    JENKINS_USER = os.getenv("JENKINS_USER", "admin")
    JENKINS_TOKEN = os.getenv("JENKINS_TOKEN", "")
    PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090")
    TEE_MODE = os.getenv("TEE_MODE", "simulated")
    GITHUB_WEBHOOK_SECRET  = os.getenv("GITHUB_WEBHOOK_SECRET", "")
    JENKINS_WEBHOOK_SECRET = os.getenv("JENKINS_WEBHOOK_SECRET", "")
    ALERTMANAGER_TOKEN     = os.getenv("ALERTMANAGER_TOKEN", "")
    CORTEX_API_TOKEN       = os.getenv("CORTEX_API_TOKEN", "")
    REDIS_URL              = os.getenv("REDIS_URL", "")
    TRUSTED_PROXY_COUNT    = _env_int("TRUSTED_PROXY_COUNT", 0)
    STRICT_WEBHOOK_VERIFICATION = _env_bool("STRICT_WEBHOOK_VERIFICATION", False)

    # Feature & mock gates
    ALLOW_MOCK_INTEGRATIONS = _env_bool("ALLOW_MOCK_INTEGRATIONS", ENV != "production")
    SEED_DEMO_DATA          = _env_bool("SEED_DEMO_DATA", ENV != "production")

    # Project / cluster defaults
    DEFAULT_JENKINS_JOB     = os.getenv("DEFAULT_JENKINS_JOB", "CortexCICD/Self-Healing-CI-CD")
    DEFAULT_K8S_NAMESPACE   = os.getenv("K8S_NAMESPACE", "default")
    DEFAULT_DEPLOYMENT_NAME = os.getenv("DEFAULT_DEPLOYMENT_NAME", "cortex-api")
    DEFAULT_SCAN_IMAGE      = os.getenv("DEFAULT_SCAN_IMAGE", "cortex-api:latest")

    # Runtime tuning & thresholds
    HEALING_POLL_INTERVAL_SECS  = _env_int("HEALING_POLL_INTERVAL_SECS", 30)
    HEALING_MAX_REPLICAS        = _env_int("HEALING_MAX_REPLICAS", 5)
    STATUS_POLLER_INTERVAL_SECS = _env_int("STATUS_POLLER_INTERVAL_SECS", 15)
    SSE_MAX_CLIENTS             = _env_int("SSE_MAX_CLIENTS", 50)
    SSE_MAX_PER_IP              = _env_int("SSE_MAX_PER_IP", 5)
    SSE_QUEUE_SIZE              = _env_int("SSE_QUEUE_SIZE", 100)

    # Security & Cookie hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = timedelta(hours=_env_int("SESSION_LIFETIME_HOURS", 8))

    @classmethod
    def validate_production_security(cls, config: dict | None = None):
        """Refuse boot in production if default or weak credentials remain."""
        import logging
        cfg = config or {}
        env_val = cfg.get("ENV") or cfg.get("FLASK_ENV") or (cls.ENV if cls.ENV != "development" else os.getenv("FLASK_ENV", cls.ENV))
        if env_val == "production":
            secret_val = cfg.get("SECRET_KEY") if "SECRET_KEY" in cfg else (os.getenv("SECRET_KEY") if os.getenv("SECRET_KEY") is not None else cls.SECRET_KEY)
            admin_pw = cfg.get("ADMIN_PASSWORD") if "ADMIN_PASSWORD" in cfg else (os.getenv("ADMIN_PASSWORD") if os.getenv("ADMIN_PASSWORD") is not None else cls.ADMIN_PASSWORD)
            secret_val = secret_val or ""
            admin_pw = admin_pw or ""
            insecure_keys = {
                "super-secret-default-key",
                "cortex-secret-key-change-in-production",
                "test-secret",
                ""
            }
            if secret_val in insecure_keys or len(secret_val) < 16:
                raise RuntimeError(
                    "[SECURITY VIOLATION] Cortex cannot boot in production mode with a default, short, or empty SECRET_KEY. "
                    "Set a secure, random SECRET_KEY environment variable."
                )

            insecure_passwords = {"admin", "admin123", "password", "root", "", "change-me-in-production"}
            if admin_pw in insecure_passwords:
                raise RuntimeError(
                    "[SECURITY VIOLATION] Cortex cannot boot in production mode with a default ADMIN_PASSWORD. "
                    "Set a strong ADMIN_PASSWORD environment variable."
                )

            _log = logging.getLogger("cortex.security")
            for optional_prod_secret in (
                "GITHUB_WEBHOOK_SECRET",
                "JENKINS_WEBHOOK_SECRET",
                "ALERTMANAGER_TOKEN",
                "CORTEX_ENCLAVE_MASTER_KEY",
            ):
                if not (cfg.get(optional_prod_secret) or os.getenv(optional_prod_secret)):
                    _log.warning(
                        "[SECURITY WARNING] %s is unset in production — related endpoints/sealing will fail closed or use ephemeral local key.",
                        optional_prod_secret,
                    )

