"""Apply checksummed additive migrations; never downgrade or reset financial data."""

from app.config import Settings
from app.database import make_database

if __name__ == "__main__":
    engine, _ = make_database(Settings().database_url)
    engine.dispose()
    print("Verified additive migrations applied; no account initialized or reset")
