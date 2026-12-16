"""The portal ("My Remembrane") and the welcome site: docs/PORTAL.md, docs/ACCOUNTS.md.

    python -m remembrane.portal --demo --reset --port 8790      # Natalie's demo account, from a fresh copy
    python -m remembrane.portal --db data/remembrane.sqlite     # a real store
"""

from remembrane.portal.app import build  # noqa: F401
