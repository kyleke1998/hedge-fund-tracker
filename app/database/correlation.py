"""
Persistence for database/correlation.csv — realized average stock correlation.

One row per session: the date, the three-month average pairwise correlation of
the QQQ basket, and how many names that reading came from. Written offline by
`pipenv run gen-correlation` and bundled into the static build, because the
browser has neither the price history nor the budget to roll the window itself.
"""

import csv
import os
import tempfile
from pathlib import Path

import pandas as pd

import app.database as _db
from app.database import CORRELATION_FILE
from app.utils.logger import get_logger
from app.utils.pd import match_target_mode

logger = get_logger(__name__)

CSV_FIELDS = ["date", "correlation", "stocks"]

# Four decimals is finer than the chart can show and keeps a regeneration from
# rewriting every line over float noise in the last digits.
_PRECISION = 4


def _round(value: object) -> object:
    """
    Round float values so repeated regeneration produces a stable diff.
    """
    return round(value, _PRECISION) if isinstance(value, float) else value


def write_correlation_rows(rows: list[dict], path: Path | str | None = None) -> Path:
    """
    Atomically write correlation rows to a QUOTE_ALL CSV (header even when empty).
    """
    target = Path(path) if path else Path(_db.DB_FOLDER) / CORRELATION_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    handle_fd, tmp = tempfile.mkstemp(
        dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp"
    )
    tmp_path = Path(tmp)
    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            for row in rows:
                writer.writerow({field: _round(row.get(field)) for field in CSV_FIELDS})
        match_target_mode(tmp, target)
        tmp_path.replace(target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return target


def load_correlation_rows(path: Path | str | None = None) -> pd.DataFrame:
    """
    Read the correlation CSV, returning an empty frame when it has not been generated.
    """
    target = Path(path) if path else Path(_db.DB_FOLDER) / CORRELATION_FILE
    if not target.exists():
        logger.warning("Correlation series not generated yet; run 'pipenv run gen-correlation'")
        return pd.DataFrame(columns=CSV_FIELDS)
    return pd.read_csv(target)
