"""
rfb_core/parsers — Per-filetype parsers for the RFB data pipeline.

Modules
-------
filename    Regex-based metadata parsing for all staging / raw filename formats.
octiv       Octiv CSV loader (Power1, Real Imp, Img Imp).
log_file    Generator .log file parser (Fpow, Rpow, time).
rfb_file    Raw .RFB power file parser ([Raw Data] section).
impedance   Bode100 impedance scan CSV reader.
hru         HRU artifact filename parser (xdcr_* .mat/.pdf).
"""
