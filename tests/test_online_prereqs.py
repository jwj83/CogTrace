from pathlib import Path
from subprocess import TimeoutExpired

from scripts.run_online_openhands import validate_prereqs


def test_docker_health_check_retries_transient_timeout(monkeypatch, tmp_path: Path):
    config = tmp_path / "llm.json"
    config.write_text('{"api_key": "real-key"}', encoding="utf-8")
    calls = 0

    def fake_run(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TimeoutExpired("docker info", 1)

    monkeypatch.setattr("scripts.run_online_openhands.subprocess.run", fake_run)
    monkeypatch.setattr("scripts.run_online_openhands.time.sleep", lambda _: None)
    benchmarks = tmp_path / "benchmarks"
    (benchmarks / "vendor" / "software-agent-sdk" / "openhands-sdk").mkdir(parents=True)
    monkeypatch.setattr("scripts.run_online_openhands.BENCHMARKS", benchmarks)

    assert (
        validate_prereqs(config, "docker", docker_health_timeout=1, docker_health_attempts=2) == []
    )
    assert calls == 2
