"""Log handlers that read what other integrations log."""

from __future__ import annotations

import logging

_LOGGER = logging.getLogger(__name__)


class LogReader(logging.Handler):
    """Reads what another integration logs, inside that integration's own call: an error of its own is logged by this
    integration instead of raised into that call."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._read(record)
        except Exception:
            _LOGGER.exception("Could not read what %s logged", record.name)

    def _read(self, record: logging.LogRecord) -> None:
        raise NotImplementedError
