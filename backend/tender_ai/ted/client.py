"""One request to the TED search, tried again when TED has a short problem."""

import logging
import time

import requests

from tender_ai.core.config import TED_SEARCH_URL

logger = logging.getLogger(__name__)
# Seconds to wait before the second, third and fourth try.
WAITS = (5, 20, 45)
SHORT_PROBLEMS = {429, 500, 502, 503, 504}


def post_search(body, timeout=30):
    """Return TED's response. A search that TED rejects raises ValueError and is not repeated."""
    for wait in (*WAITS, None):
        try:
            response = requests.post(TED_SEARCH_URL, json=body, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as error:
            if wait is None:
                raise
            problem = type(error).__name__
        else:
            if response.status_code == 400:
                raise ValueError(f"TED rejected the search: {response.text[:200]}")
            if wait is None or response.status_code not in SHORT_PROBLEMS:
                response.raise_for_status()
                return response
            problem = f"error {response.status_code}"
        logger.warning("TED did not answer (%s). Trying again in %s seconds.", problem, wait)
        time.sleep(wait)
