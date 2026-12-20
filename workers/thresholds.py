"""Derived NRFA threshold values (m3/s), checked 2026-12-20.

Raw NRFA series are licence-restricted and never enter the warehouse;
only these published derived threshold values are stored, with the
required acknowledgement. Saxons Lode QMED was not returned by NRFA
and stays None -- never guessed.
"""
NRFA_ACKNOWLEDGEMENT = "Data from the UK National River Flow Archive"
THRESHOLDS_BY_EA_ID = {
    "2005": {"bankfull": 220.0, "qmed": 304.525, "q05": 153.0},   # Montford
    "2134": {"bankfull": 285.0, "qmed": 380.733, "q05": 208.9},   # Buildwas
    "2001": {"bankfull": 420.0, "qmed": 341.471, "q05": 207.0},   # Bewdley
    "2032": {"bankfull": 340.0, "qmed": None, "q05": 298.0},      # Saxons Lode
    "2057": {"bankfull": 460.0, "qmed": 495.0, "q05": 387.0},     # Haw Bridge
}
