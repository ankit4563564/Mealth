"""Run a background worker: ``python -m app.workers``.

No job kinds are registered yet; feature milestones (document OCR, extraction,
reminders) add handlers to ``build_registry``.
"""

from __future__ import annotations

import asyncio
import signal

from app.core.config import get_settings
from app.core.database import create_engine, create_session_factory
from app.core.logging import configure_logging
from app.workers.runner import HandlerRegistry, Worker


def build_registry() -> HandlerRegistry:
    return HandlerRegistry()


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    engine = create_engine(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    try:
        await Worker(create_session_factory(engine), build_registry()).run_forever(stop)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
