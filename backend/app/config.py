from decimal import Decimal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite:///./paper.db"
    paper_initial_cash: Decimal = Field(default=Decimal(1000), gt=0, decimal_places=2, max_digits=12)
    control_token: str = ""
    worker_autostart: bool = False
    book_samples_per_league: int = Field(default=1, ge=0, le=5)
    kalshi_base_url: str = "https://api.elections.kalshi.com/trade-api/v2"
    scan_interval_seconds: int = Field(default=60, ge=30)
    kalshi_requests_per_second: float = Field(default=2, gt=0, le=5)
    scan_series: list[str] = Field(
        default_factory=lambda: [
            "KXNFLGAME",
            "KXNFLSPREAD",
            "KXNFLTOTAL",
            "KXNBAGAME",
            "KXNBASPREAD",
            "KXNBATOTAL",
        ]
    )
    sportsdataio_api_key: str = ""
    odds_api_key: str = ""
    sportsdataio_production_access: bool = False
    research_directory: str = "./research"
