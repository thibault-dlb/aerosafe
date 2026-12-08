"""These unit tests also run in the API suite (see `tests/reuse.py`)."""

from tests import reuse
from tests.unit import test_anomaly_scoring

reuse.share(test_anomaly_scoring, globals())
