"""Operational messages go to stderr so command output stays usable."""

import logging
import os


def configure_logging():
    logging.basicConfig(
        level=os.getenv("TENDER_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s level=%(levelname)s module=%(name)s %(message)s",
    )
