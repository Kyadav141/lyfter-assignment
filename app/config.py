import os
from typing import Optional

class Config:
    """Load configuration from environment variables."""
    
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:////data/app.db")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    WEBHOOK_SECRET: Optional[str] = os.getenv("WEBHOOK_SECRET")
    
    @staticmethod
    def validate() -> None:
        """Validate that all required config is set."""
        if not Config.WEBHOOK_SECRET:
            raise ValueError("WEBHOOK_SECRET environment variable must be set")

config = Config()
