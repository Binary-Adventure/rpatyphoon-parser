import logging
from os import path
from time import sleep

from source.database.get_links import get_links
from source.database.constants import TEMP_PDF_DIR_PATH
from source.database.parse_bulletin import get_tables

log = logging.getLogger(__name__)


def update_cache(tries: int = 2, pause: float = 3.0, max_fail_streak: int = 3):
    """Download and cache every missing period. Already cached files are skipped, so a rerun resumes.
    Stops after `max_fail_streak` periods in a row fail: that is the network being down, not one bad file."""
    links = get_links()
    failed, streak = [], 0
    for period, href in sorted(links.items()):
        if path.exists(path.join(TEMP_PDF_DIR_PATH, f'{period}.json')):
            continue
        for attempt in range(1, tries + 1):
            try:
                get_tables(period, href)
                streak = 0
                break
            except Exception as e:
                log.warning('%s: attempt %s/%s failed: %s', period, attempt, tries, type(e).__name__)
                sleep(pause * attempt)
        else:
            failed.append(period)
            streak += 1
            if streak >= max_fail_streak:
                log.error('%s periods in a row failed, stopping. Rerun to resume.', streak)
                break
        sleep(0.5)
    log.info('Cache done: %s periods total, failed %s %s', len(links), len(failed), failed)
    return failed
