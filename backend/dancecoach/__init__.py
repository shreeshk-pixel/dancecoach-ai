"""DanceCoach AI pure pipeline package.

Layering rule: this package never imports from ``app`` (FastAPI/SQLAlchemy), so every stage
can be unit-tested without a web server or database.
"""

__version__ = "0.2.0"
SCORING_VERSION = "v2-3b"
