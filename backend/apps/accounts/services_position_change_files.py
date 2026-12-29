"""Removes the stored files of position change documents that no longer exist."""
from __future__ import annotations

import logging

from django.db.models.fields.files import FieldFile

logger = logging.getLogger(__name__)


def delete_stored_files(files: list[FieldFile]) -> None:
    """Call after the rows are gone. Never raises: storage that does not answer must not bring back what the manager removed."""
    for stored_file in files:
        try:
            stored_file.delete(save=False)
        except Exception:
            logger.warning('Could not delete the stored position change file %s', stored_file.name, exc_info=True)
