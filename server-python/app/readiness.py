"""Read-only readiness for account login and media metadata, not analysis."""
from concurrent.futures import ThreadPoolExecutor

from .doctor import check_mysql, check_redis


def check_account_readiness() -> dict:
    def run(item):
        name, check = item
        try:
            check()
            return {"name": name, "ready": True}
        except Exception:
            # Connector errors may include configuration or credentials.
            return {"name": name, "ready": False}

    with ThreadPoolExecutor(max_workers=2) as pool:
        checks = list(pool.map(run, [("mysql", check_mysql), ("redis", check_redis)]))
    return {"scope": "account-library", "ready": all(row["ready"] for row in checks), "checks": checks}
