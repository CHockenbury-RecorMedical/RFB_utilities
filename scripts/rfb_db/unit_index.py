#!/usr/bin/env python3
"""
rfb_db/unit_index.py

SQLite-backed unit history index for the RFB data pipeline.

Provides a persistent, queryable index of all known units, test runs, file
locations, and associated metadata.  The database is written to a local file
(default: ``scripts/rfb_db/rfb_unit_index.db``) and can be rebuilt at any
time from a staging directory or a raw source tree.

Schema overview
---------------
    units         — one row per unit serial number with summary counts
    runs          — one row per (unit, run_label, file) discovered
    impedance     — one row per impedance scan file
    hru_files     — one row per HRU artifact file

Public API
----------
    UnitIndex(db_path=None)
        .build_from_staging(staging_dir, *, clear=True) -> int   # units indexed
        .build_from_source(base_path, *, clear=True)    -> int
        .get_unit(unit_id)                              -> dict | None
        .get_all_units()                                -> list[str]
        .get_runs(unit_id)                              -> list[dict]
        .get_impedance_scans(unit_id)                   -> list[dict]
        .query(source, has_impedance, has_hru, ...)     -> list[dict]
        .summary_df()                                   -> pd.DataFrame
        .runs_df(unit_id=None)                          -> pd.DataFrame
        .export_csv(path)                               -> None
        .close()

Usage example
-------------
    from pathlib import Path
    from rfb_db.unit_index import UnitIndex

    idx = UnitIndex()
    n   = idx.build_from_staging(Path(r"O:\\...\\M5118\\staging"))
    print(f"Indexed {n} units")

    df = idx.summary_df()
    print(df.to_string())

    missing_imp = idx.query(has_impedance=False)
    print([u["unit_id"] for u in missing_imp])
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


# ---------------------------------------------------------------------------
# Default DB location (sibling file in scripts/rfb_db/)
# ---------------------------------------------------------------------------

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "rfb_unit_index.db"


# ---------------------------------------------------------------------------
# Schema SQL
# ---------------------------------------------------------------------------

_SCHEMA_SQL = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS units (
    unit_id        TEXT PRIMARY KEY,
    first_seen     TEXT,
    last_seen      TEXT,
    total_runs     INTEGER DEFAULT 0,
    has_impedance  INTEGER DEFAULT 0,
    has_hru        INTEGER DEFAULT 0,
    notes          TEXT    DEFAULT ''
);

CREATE TABLE IF NOT EXISTS runs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    unit_id        TEXT    NOT NULL,
    run_label      TEXT    NOT NULL,
    source         TEXT    NOT NULL,
    run_number     INTEGER,
    cycle          INTEGER,
    file_type      TEXT,
    file_path      TEXT    NOT NULL,
    mtime          TEXT,
    indexed_at     TEXT    NOT NULL,
    FOREIGN KEY (unit_id) REFERENCES units(unit_id)
);

CREATE TABLE IF NOT EXISTS impedance_scans (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    unit_id        TEXT    NOT NULL,
    run_label      TEXT    NOT NULL,
    is_retest      INTEGER DEFAULT 0,
    retest_suffix  TEXT    DEFAULT '',
    file_path      TEXT    NOT NULL,
    mtime          TEXT,
    indexed_at     TEXT    NOT NULL,
    FOREIGN KEY (unit_id) REFERENCES units(unit_id)
);

CREATE TABLE IF NOT EXISTS hru_files (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    lot            TEXT,
    unit_id        TEXT,
    timestamp_token TEXT,
    timestamp_iso  TEXT,
    file_type      TEXT,
    file_path      TEXT    NOT NULL,
    mtime          TEXT,
    indexed_at     TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_runs_unit   ON runs(unit_id);
CREATE INDEX IF NOT EXISTS idx_runs_label  ON runs(unit_id, run_label);
CREATE INDEX IF NOT EXISTS idx_imp_unit    ON impedance_scans(unit_id);
CREATE INDEX IF NOT EXISTS idx_hru_unit    ON hru_files(unit_id);
"""


# ---------------------------------------------------------------------------
# UnitIndex
# ---------------------------------------------------------------------------

class UnitIndex:
    """Persistent unit history index backed by SQLite.

    Parameters
    ----------
    db_path : Path to the SQLite database file.
              Pass ``None`` or ``":memory:"`` for a transient in-memory
              database (useful for testing).
    """

    def __init__(self, db_path: Path | str | None = DEFAULT_DB_PATH) -> None:
        if db_path is None or str(db_path) == ":memory:":
            self._path = ":memory:"
        else:
            self._path = str(db_path)
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)

        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    def __enter__(self) -> "UnitIndex":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def close(self) -> None:
        """Close the database connection."""
        if self._conn:
            self._conn.close()

    # ------------------------------------------------------------------
    # Schema init
    # ------------------------------------------------------------------

    def _init_schema(self) -> None:
        self._conn.executescript(_SCHEMA_SQL)
        self._conn.commit()

    # ------------------------------------------------------------------
    # Population from staging tree
    # ------------------------------------------------------------------

    def build_from_staging(self, staging_dir: Path, *, clear: bool = True) -> int:
        """Populate the index by scanning a staging tree.

        Understands the layout produced by ``consolidate_test_runs.py``::

            staging/{unit}/original/
            staging/{unit}/{source}_run{N}/
            staging/{unit}/impedance_scans/

        Parameters
        ----------
        staging_dir : Root of the staging directory.
        clear       : If ``True`` (default), wipe all existing rows before
                      rebuilding so the index exactly reflects current state.

        Returns
        -------
        int — number of distinct units indexed.
        """
        import sys
        _scripts = Path(__file__).resolve().parents[1]
        if str(_scripts) not in sys.path:
            sys.path.insert(0, str(_scripts))

        from rfb_core.scanners import scan_staging_tree  # noqa: PLC0415

        if clear:
            self._clear_rfb_tables()

        records = scan_staging_tree(staging_dir)
        now = datetime.now().isoformat()

        with self._conn:
            for unit_id, rec in records.items():
                # Gather all mtimes to compute first/last seen timestamps
                all_mtimes = [
                    sf.mtime
                    for run in rec.runs
                    for sf in run.files
                    if sf.mtime
                ]
                all_mtimes += [sf.mtime for sf in rec.impedance_files if sf.mtime]

                first_seen = (
                    datetime.fromtimestamp(min(all_mtimes)).isoformat()
                    if all_mtimes else now
                )
                last_seen = (
                    datetime.fromtimestamp(max(all_mtimes)).isoformat()
                    if all_mtimes else now
                )

                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO units
                        (unit_id, first_seen, last_seen, total_runs,
                         has_impedance, has_hru)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        unit_id,
                        first_seen,
                        last_seen,
                        len(rec.runs),
                        1 if rec.impedance_files else 0,
                        1 if rec.hru_files else 0,
                    ),
                )

                # Run files
                for run in rec.runs:
                    for sf in run.files:
                        mtime_iso = (
                            datetime.fromtimestamp(sf.mtime).isoformat()
                            if sf.mtime else None
                        )
                        self._conn.execute(
                            """
                            INSERT INTO runs
                                (unit_id, run_label, source, run_number, cycle,
                                 file_type, file_path, mtime, indexed_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                unit_id,
                                run.run_label,
                                run.source,
                                run.run_number,
                                sf.meta.cycle if sf.meta else None,
                                sf.file_type,
                                str(sf.path),
                                mtime_iso,
                                now,
                            ),
                        )

                # Impedance scan files
                for sf in rec.impedance_files:
                    stem   = sf.path.stem
                    parts  = stem.split("_impedance", maxsplit=1)
                    suffix = parts[1].lstrip("_") if len(parts) == 2 else ""
                    is_ret = 1 if suffix else 0
                    rl     = f"impedance_{suffix}" if suffix else "impedance"
                    mtime_iso = (
                        datetime.fromtimestamp(sf.mtime).isoformat()
                        if sf.mtime else None
                    )
                    self._conn.execute(
                        """
                        INSERT INTO impedance_scans
                            (unit_id, run_label, is_retest, retest_suffix,
                             file_path, mtime, indexed_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (unit_id, rl, is_ret, suffix, str(sf.path), mtime_iso, now),
                    )

        self._refresh_unit_counts()
        return len(records)

    def build_from_source(
        self,
        base_path: Path,
        *,
        extensions: frozenset[str] | None = None,
        clear: bool = True,
    ) -> int:
        """Populate the index by scanning a raw source tree (pre-staging).

        Uses consolidated filename parsing to infer unit identifiers.  Files
        whose names do not match the consolidated pattern are skipped.

        Parameters
        ----------
        base_path  : Root directory to scan recursively.
        extensions : File extensions to include.  Defaults to RFB_DATA_EXTS.
        clear      : Wipe existing rows before scanning.

        Returns
        -------
        int — number of distinct unit_ids discovered.
        """
        import sys
        _scripts = Path(__file__).resolve().parents[1]
        if str(_scripts) not in sys.path:
            sys.path.insert(0, str(_scripts))

        from rfb_core.scanners import find_rfb_data_files, RFB_DATA_EXTS  # noqa: PLC0415

        if clear:
            self._clear_rfb_tables()

        exts  = extensions or RFB_DATA_EXTS
        files = find_rfb_data_files(base_path, extensions=exts)
        now   = datetime.now().isoformat()

        unit_ids: set[str] = set()

        with self._conn:
            for sf in files:
                if sf.meta is None:
                    continue
                uid = sf.meta.unit_id
                unit_ids.add(uid)

                mtime_iso = (
                    datetime.fromtimestamp(sf.mtime).isoformat()
                    if sf.mtime else None
                )

                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO units
                        (unit_id, first_seen, last_seen, total_runs)
                    VALUES (?, ?, ?, 0)
                    """,
                    (uid, mtime_iso or now, mtime_iso or now),
                )

                self._conn.execute(
                    """
                    INSERT INTO runs
                        (unit_id, run_label, source, run_number, cycle,
                         file_type, file_path, mtime, indexed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        uid,
                        sf.meta.run_label,
                        sf.meta.source,
                        sf.meta.run_number,
                        sf.meta.cycle,
                        sf.file_type,
                        str(sf.path),
                        mtime_iso,
                        now,
                    ),
                )

        self._refresh_unit_counts()
        return len(unit_ids)

    # ------------------------------------------------------------------
    # Point queries
    # ------------------------------------------------------------------

    def get_unit(self, unit_id: str) -> dict | None:
        """Return a summary dict for one unit, or ``None`` if not indexed."""
        row = self._conn.execute(
            "SELECT * FROM units WHERE unit_id = ?", (unit_id,)
        ).fetchone()
        return dict(row) if row else None

    def get_all_units(self) -> list[str]:
        """Return sorted list of all indexed ``unit_id`` strings."""
        rows = self._conn.execute(
            "SELECT unit_id FROM units ORDER BY unit_id"
        ).fetchall()
        return [r["unit_id"] for r in rows]

    def get_runs(self, unit_id: str) -> list[dict]:
        """Return all run records for *unit_id* (one dict per file)."""
        rows = self._conn.execute(
            "SELECT * FROM runs WHERE unit_id = ? ORDER BY run_label, cycle",
            (unit_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_impedance_scans(self, unit_id: str) -> list[dict]:
        """Return impedance scan records for *unit_id*."""
        rows = self._conn.execute(
            """SELECT * FROM impedance_scans
               WHERE unit_id = ?
               ORDER BY is_retest, retest_suffix""",
            (unit_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Filtered queries
    # ------------------------------------------------------------------

    def query(
        self,
        *,
        source: str | None = None,
        has_impedance: bool | None = None,
        has_hru: bool | None = None,
        unit_ids: list[str] | None = None,
    ) -> list[dict]:
        """Flexible unit-level query with optional filters.

        Parameters
        ----------
        source        : Restrict to units that have at least one run with this
                        source label (e.g. ``"original"``, ``"debug"``).
        has_impedance : ``True`` → units with impedance scans only;
                        ``False`` → units without.
        has_hru       : ``True`` → units with HRU files only; ``False`` → without.
        unit_ids      : Explicit allow-list of ``unit_id`` values.

        Returns list of unit summary dicts matching **all** criteria.
        """
        conditions: list[str] = []
        params:     list[Any] = []
        join_runs   = False

        if source:
            join_runs = True
            conditions.append("r.source = ?")
            params.append(source)

        if has_impedance is not None:
            conditions.append("u.has_impedance = ?")
            params.append(1 if has_impedance else 0)

        if has_hru is not None:
            conditions.append("u.has_hru = ?")
            params.append(1 if has_hru else 0)

        if unit_ids:
            ph = ",".join("?" * len(unit_ids))
            conditions.append(f"u.unit_id IN ({ph})")
            params.extend(unit_ids)

        sql = "SELECT DISTINCT u.* FROM units u"
        if join_runs:
            sql += " JOIN runs r ON r.unit_id = u.unit_id"
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY u.unit_id"

        rows = self._conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # DataFrame views
    # ------------------------------------------------------------------

    def summary_df(self) -> pd.DataFrame:
        """Return a :class:`pd.DataFrame` with one row per unit.

        Columns: ``unit_id``, ``first_seen``, ``last_seen``, ``total_runs``,
        ``has_impedance``, ``has_hru``, ``distinct_runs``, ``distinct_sources``,
        ``max_cycle``, ``notes``.
        """
        return pd.read_sql_query(
            """
            SELECT
                u.unit_id,
                u.first_seen,
                u.last_seen,
                u.total_runs,
                u.has_impedance,
                u.has_hru,
                COUNT(DISTINCT r.run_label) AS distinct_runs,
                COUNT(DISTINCT r.source)    AS distinct_sources,
                MAX(r.cycle)                AS max_cycle,
                u.notes
            FROM units u
            LEFT JOIN runs r ON r.unit_id = u.unit_id
            GROUP BY u.unit_id
            ORDER BY u.unit_id
            """,
            self._conn,
        )

    def runs_df(self, unit_id: str | None = None) -> pd.DataFrame:
        """Return a :class:`pd.DataFrame` of all run records.

        Optionally filtered to *unit_id*.  Columns mirror the ``runs`` table.
        """
        sql    = "SELECT * FROM runs"
        params: list[Any] = []
        if unit_id:
            sql += " WHERE unit_id = ?"
            params.append(unit_id)
        sql += " ORDER BY unit_id, run_label, cycle"
        return pd.read_sql_query(sql, self._conn, params=params)

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def export_csv(self, path: Path) -> None:
        """Write the unit summary to a CSV file at *path*."""
        self.summary_df().to_csv(path, index=False)
        print(f"Unit index exported to: {path}")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _clear_rfb_tables(self) -> None:
        """Delete all rows from all index tables."""
        with self._conn:
            for table in ("runs", "impedance_scans", "hru_files", "units"):
                self._conn.execute(f"DELETE FROM {table}")  # noqa: S608

    def _refresh_unit_counts(self) -> None:
        """Recompute ``total_runs`` in the units table from actual run counts."""
        with self._conn:
            self._conn.execute(
                """
                UPDATE units
                SET total_runs = (
                    SELECT COUNT(DISTINCT run_label)
                    FROM runs
                    WHERE runs.unit_id = units.unit_id
                )
                """
            )
