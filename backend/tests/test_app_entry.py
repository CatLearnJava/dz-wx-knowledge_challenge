"""代码启动入口单测：验证 APP_HOST/APP_PORT 配置读取与 uvicorn 启动参数。"""

from __future__ import annotations

from types import SimpleNamespace

import uvicorn

from app import main
from app.core.config import Settings


def test_app_host_port_defaults_and_env_override(monkeypatch) -> None:
    defaults = Settings(_env_file=None)
    assert defaults.app_host == "0.0.0.0"
    assert defaults.app_port == 8000

    monkeypatch.setenv("APP_HOST", "127.0.0.1")
    monkeypatch.setenv("APP_PORT", "9001")
    overridden = Settings(_env_file=None)
    assert overridden.app_host == "127.0.0.1"
    assert overridden.app_port == 9001


def test_run_server_uses_settings(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def _fake_run(app_path: str, **kwargs: object) -> None:
        captured["app"] = app_path
        captured.update(kwargs)

    monkeypatch.setattr(
        main,
        "settings",
        SimpleNamespace(app_host="0.0.0.0", app_port=9123, debug=True),
    )
    monkeypatch.setattr(uvicorn, "run", _fake_run)

    main.run_server()

    assert captured == {
        "app": "app.main:app",
        "host": "0.0.0.0",
        "port": 9123,
        "reload": True,
    }
