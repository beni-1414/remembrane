import os
from pathlib import Path

os.environ.setdefault("REMEMBRANE_RXNAV_OFFLINE", "1")   # RxNorm answers from the fixtures below and the lexicon

from remembrane import config  # noqa: E402

# the RxNav answers the tests use, kept with the tests (no network, and no dependence on data/)
config.RXNAV_CACHE_DIR = Path(__file__).parent / "fixtures" / "rxnav_cache"
