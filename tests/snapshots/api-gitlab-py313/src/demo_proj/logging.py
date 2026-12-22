"""Structlog logging configured on top of the standard library's logging module.

Every record is routed through a stdlib handler via `ProcessorFormatter`, so that
application logs and third-party library logs (httpx, uvicorn, sqlalchemy) come out
in the same shape: human-readable text or JSON on stderr, according to
`LoggingSettings.format`. Python warnings are routed through the same handler. There
is no log file on purpose: stderr is what containers and process managers collect.
"""

import io
import logging
import sys
from typing import Final

import structlog

from demo_proj.settings import LoggingSettings

# Doubles as the "already configured" flag; logging.root.handlers isn't safe since
# pytest installs a capture handler around every test.
_installed: Final[list[logging.Handler]] = []

# Shared between structlog's chain and foreign_pre_chain, so library and
# application logs render identically.
_SHARED_PROCESSORS: Final = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_logger_name,
    structlog.stdlib.add_log_level,
    structlog.processors.TimeStamper(fmt="iso", utc=True),
    structlog.processors.StackInfoRenderer(),
]


def get_logger(name: str | None = None) -> structlog.typing.FilteringBoundLogger:
    """Return a structlog logger, safe to call at import time before setup.

    Args:
        name: Logger name, conventionally the calling module's `__name__`.
    """
    return structlog.get_logger(name)


def _force_utf8_stderr() -> None:
    """Make console output survive a non-UTF-8 terminal, common on Windows.

    `reconfigure` mutates the existing wrapper in place. Rebinding `sys.stderr` to a
    fresh `TextIOWrapper` would leave the original free to be garbage collected,
    closing the underlying buffer out from under the replacement. Setting `PYTHONUTF8`
    would do the same, but an installed console script cannot set its own environment.
    """
    if isinstance(sys.stderr, io.TextIOWrapper):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")


def _drop_color_message(
    _logger: structlog.typing.WrappedLogger,
    _method: str,
    event_dict: structlog.typing.EventDict,
) -> structlog.typing.EventDict:
    """Drop uvicorn's second copy of a message, the one with terminal colors."""
    event_dict.pop("color_message", None)
    return event_dict


def _build_formatter(*, as_json: bool) -> logging.Formatter:
    """Build a formatter that renders structlog and stdlib records the same way."""
    # show_locals is on by default, and would log every variable of every frame:
    # passwords, tokens and whole request bodies.
    render = (
        [
            # JSONRenderer needs tracebacks pre-serialized, or exc_info is just `true`.
            structlog.processors.ExceptionRenderer(
                structlog.tracebacks.ExceptionDictTransformer(show_locals=False)
            ),
            structlog.processors.JSONRenderer(),
        ]
        if as_json
        else [
            structlog.dev.ConsoleRenderer(
                colors=sys.stderr.isatty(),
                exception_formatter=structlog.dev.RichTracebackFormatter(
                    show_locals=False
                ),
            )
        ]
    )
    return structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=[
            # A library's `extra={...}` fields, which are dropped otherwise.
            structlog.stdlib.ExtraAdder(),
            _drop_color_message,
            *_SHARED_PROCESSORS,
        ],
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            *render,
        ],
    )


def setup_logging(settings: LoggingSettings) -> None:
    """Configure logging for the application, idempotently.

    Args:
        settings: Logging configuration supplied by the host application.
    """
    if _installed:
        return

    _force_utf8_stderr()
    level = logging.getLevelNamesMapping()[settings.level]
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_build_formatter(as_json=settings.format == "json"))

    # Added, not replaced: pytest's capture handler and any host handlers keep working.
    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(handler)
    _installed.append(handler)
    logging.captureWarnings(True)

    structlog.configure(
        processors=[
            *_SHARED_PROCESSORS,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        # Drop events below the threshold before they are ever formatted.
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.stdlib.LoggerFactory(),
        # Off, so a logger made at import time follows a later setup_logging or
        # reset_logging; caching would pin it to whichever configuration it first used.
        cache_logger_on_first_use=False,
    )


def reset_logging() -> None:
    """Detach everything `setup_logging` installed and reset structlog."""
    root = logging.getLogger()
    for handler in _installed:
        root.removeHandler(handler)
        handler.close()
    _installed.clear()
    logging.captureWarnings(False)
    structlog.reset_defaults()
