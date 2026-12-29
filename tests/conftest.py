"""Tests must not import a developer's live credentials or Judge settings."""

import os
import pytest


@pytest.fixture(autouse=True)
def offline_judge(monkeypatch, tmp_path):
    from pathlib import Path

    monkeypatch.setattr(
        "agenteval.judge_archive.root", lambda: tmp_path / "judge-responses"
    )

    monkeypatch.setattr(
        "agenteval.credentials.ENV_FILE",
        Path(__file__).parent / "no-credentials.invalid",
    )
    for key in list(os.environ):
        if key.startswith("AGENTEVAL_JUDGE_") or key in (
            "AGENTEVAL_MAIN_FULL_TEXT",
            "DASHSCOPE_API_KEY",
            "MOONSHOT_API_KEY",
            "DEEPSEEK_JUDGE_API_KEY",
        ):
            monkeypatch.delenv(key)
    monkeypatch.setattr("agenteval.store.config", lambda: None)
