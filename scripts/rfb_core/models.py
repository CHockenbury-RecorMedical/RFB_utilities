#!/usr/bin/env python3
"""
rfb_core/models.py

Shared data models for the RFB analysis pipeline.  All modules in rfb_core
and rfb_db import their shared types from here to avoid circular dependencies.

Hierarchy
---------
    UnitRecord
      └─ runs          : list[TestRun]
           └─ files    : list[ScanFile]  (each file has a FileMeta)
      └─ impedance_files : list[ScanFile]
      └─ hru_files       : list[ScanFile]
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# File-level metadata
# ---------------------------------------------------------------------------

@dataclass
class FileMeta:
    """Metadata parsed from a consolidated staging filename.

    Staging filenames follow the pattern produced by consolidate_test_runs.py:
        {unit_id}_{source}_run{N}[_cycle{M}][_{descriptor}].{ext}

    Examples
    --------
        043108_debug_run1_cycle2.csv
        043108_original_run1.mat
        043108_retest_run2_cycle1_log.log
        043108_original_run1_cycle1_octiv_py.csv
    """
    unit_id:    str
    source:     str            # 'original' | 'debug' | 'retest' | 'unknown'
    run_number: int
    run_label:  str            # e.g. 'debug_run1', 'original'
    cycle:      Optional[int] = None
    descriptor: str           = ""    # e.g. 'octiv_py', 'log', ''
    path:       Optional[Path] = None
    file_type:  str           = ""    # 'octiv_csv' | 'log' | 'rfb' | 'mat' | 'impedance' | ...


@dataclass
class ScanFile:
    """A discovered file together with its type and optional parsed metadata."""
    path:       Path
    file_type:  str            # 'octiv_csv' | 'log' | 'rfb' | 'mat' | 'impedance'
                               # 'hru_mat' | 'hru_pdf' | 'txt' | 'unknown'
    meta:       Optional[FileMeta] = None
    mtime:      float = 0.0    # st_mtime from os.stat
    ctime:      float = 0.0    # st_ctime from os.stat


# ---------------------------------------------------------------------------
# Test-run aggregates
# ---------------------------------------------------------------------------

@dataclass
class TestRun:
    """All files belonging to a single test run for one unit.

    A "run" corresponds to one folder of files from the source tree, i.e. one
    attempt/session of RFB testing.  Multiple cycles may be present within a
    single run.
    """
    unit_id:    str
    run_label:  str            # e.g. 'debug_run1', 'original'
    source:     str            # 'original' | 'debug' | 'retest' | 'unknown'
    run_number: int
    files:      list[ScanFile] = field(default_factory=list)

    @property
    def cycles(self) -> list[int]:
        """Sorted list of cycle numbers present in this run."""
        seen = {
            f.meta.cycle
            for f in self.files
            if f.meta and f.meta.cycle is not None
        }
        return sorted(seen)

    @property
    def file_types(self) -> list[str]:
        """Unique file types present in this run."""
        return sorted({f.file_type for f in self.files})


@dataclass
class UnitRecord:
    """Aggregated history record for a single unit serial number.

    Collects all runs, impedance scans, and HRU artifacts discovered for the
    unit across the entire source / staging tree.
    """
    unit_id:          str
    runs:             list[TestRun]  = field(default_factory=list)
    impedance_files:  list[ScanFile] = field(default_factory=list)
    hru_files:        list[ScanFile] = field(default_factory=list)

    @property
    def all_sources(self) -> list[str]:
        """Unique test sources present for this unit (sorted)."""
        return sorted({r.source for r in self.runs})

    @property
    def total_cycles(self) -> int:
        """Total number of distinct (run, cycle) pairs across all runs."""
        return sum(len(r.cycles) for r in self.runs)

    @property
    def has_impedance(self) -> bool:
        return bool(self.impedance_files)

    @property
    def has_hru(self) -> bool:
        return bool(self.hru_files)
