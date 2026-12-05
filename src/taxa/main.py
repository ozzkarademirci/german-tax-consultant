"""Entry point: wires settings, the composition root and the CLI adapter."""

from __future__ import annotations

import uvicorn

from taxa.adapters.driving.cli.app import create_app
from taxa.adapters.driving.web.app import create_web_app
from taxa.bootstrap import build_app
from taxa.config import load_settings


def main() -> None:
    settings = load_settings()

    def serve(host: str, port: int) -> None:
        web = create_web_app(app_factory=lambda: build_app(settings))
        # No access log, so request paths and queries never reach the terminal (AC-11.11).
        uvicorn.run(web, host=host, port=port, access_log=False, log_level="warning")

    create_app(
        app_factory=lambda: build_app(settings),
        exports_dir=lambda: settings.data_dir / "exports",
        serve=serve,
    )()


if __name__ == "__main__":
    main()
