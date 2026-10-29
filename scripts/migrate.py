"""Apply checksummed additive migrations; never downgrade or reset financial data."""

import argparse

from app.config import Settings
from app.database import make_database
from sqlalchemy.engine import make_url

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-postgresql", action="store_true")
    args = parser.parse_args()
    url = Settings().database_url
    if args.require_postgresql and make_url(url).get_backend_name() != "postgresql":
        parser.error("Production deployment requires an explicit PostgreSQL DATABASE_URL")
    engine, _ = make_database(url)
    engine.dispose()
    print("Verified additive migrations applied; no account initialized or reset")
