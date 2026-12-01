import pytest


@pytest.fixture(autouse=True)
def no_background_analysis(monkeypatch):
    # HTTP tests must never drain a developer's real queue or call paid models.
    monkeypatch.setenv("ANALYSIS_WORKER_ENABLED", "false")
