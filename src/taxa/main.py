"""Entry point: wires settings, logging, the composition root and the driving adapters."""

from __future__ import annotations

import logging

import uvicorn

from taxa.adapters.driving.cli.app import create_app
from taxa.adapters.driving.web.app import create_web_app
from taxa.bootstrap import build_app
from taxa.config import load_settings
from taxa.logging_config import configure_logging, resolve_level

logger = logging.getLogger(__name__)


def main() -> None:
    settings = load_settings()
    configure_logging(resolve_level(settings.log_level, logging.WARNING))

    def serve(host: str, port: int) -> None:
        level = resolve_level(settings.log_level, logging.INFO)
        configure_logging(level)
        logger.info("serving on %s:%d", host, port)
        web = create_web_app(app_factory=lambda: build_app(settings))
        # uvicorn's access log stays off: it prints raw paths and queries (AC-11.11). The web
        # adapter logs route templates instead (AC-11.14).
        uvicorn.run(
            web,
            host=host,
            port=port,
            access_log=False,
            log_level=logging.getLevelName(level).lower(),
        )

    create_app(
        app_factory=lambda: build_app(settings),
        exports_dir=lambda: settings.data_dir / "exports",
        serve=serve,
    )()


if __name__ == "__main__":
    main()
