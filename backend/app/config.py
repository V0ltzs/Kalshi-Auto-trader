from decimal import Decimal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite:///./paper.db"
    paper_initial_cash: Decimal = Field(default=Decimal(1000), gt=0, decimal_places=2, max_digits=12)
    control_token: str = ""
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
    background_workers_enabled: bool = True
    worker_heartbeat_seconds: int = Field(default=5, ge=1, le=10)
    worker_lease_seconds: int = Field(default=30, ge=20, le=120)
    worker_supervision_enabled: bool = False
    worker_supervision_seconds: int = Field(default=15, ge=1, le=60)
    maintenance_interval_seconds: int = Field(default=15, ge=5, le=60)
    public_data_refresh_seconds: int = Field(default=21600, ge=3600)
    book_snapshots_per_cycle: int = Field(default=12, ge=1, le=200)
    paper_execution_latency_ms: int = Field(default=250, ge=0, le=5000)
    paper_max_slippage: Decimal = Field(default=Decimal(".01"), ge=0, le=Decimal(".03"))
    # Research authority is separate from paper execution and never grants promotion.
    learning_enabled: bool = True
    learning_training_enabled: bool = True
    learning_poll_seconds: int = Field(default=30, ge=1, le=3600)
    learning_collect_seconds: int = Field(default=21600, ge=60)
    learning_daily_seconds: int = Field(default=86400, ge=60)
    learning_review_seconds: int = Field(default=604800, ge=60)
    learning_min_new_games_nfl: int = Field(default=32, ge=1)
    learning_min_new_games_nba: int = Field(default=100, ge=1)
    learning_training_timeout_seconds: int = Field(default=300, ge=10, le=1800)
    learning_min_free_disk_mib: int = Field(default=1024, ge=1024)
    learning_max_attempts: int = Field(default=3, ge=1, le=3)
    learning_max_shadow_models: int = Field(default=4, ge=1, le=4)
    learning_forward_min_games: int = Field(default=100, ge=100)
    learning_forward_min_weeks: int = Field(default=10, ge=10)
    forward_primary_games: int = Field(default=400, ge=400)
    forward_primary_weeks: int = Field(default=20, ge=20)
    forward_holdout_games: int = Field(default=200, ge=200)
    forward_holdout_weeks: int = Field(default=10, ge=10)
    backup_directory: str = "./backups"
    backup_retention: int = Field(default=7, ge=2, le=100)
