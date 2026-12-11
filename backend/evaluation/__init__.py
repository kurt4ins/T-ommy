"""Measuring the quality of plans and rebuilds without a pilot.

A fixed set of synthetic people and events is played against the real application: every person
registers, fills in the profile, sets a goal and gets routes over HTTP, then events happen to them.
The numbers of the specification's five metrics are computed from what the service answered and
from an independent check of every step. ``python -m evaluation`` (``make eval``) writes the report.
"""
