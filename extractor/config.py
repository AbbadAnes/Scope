from dataclasses import dataclass
import os


@dataclass
class ExtractorConfig:
    database_url: str = os.getenv("DATABASE_URL", "")
    api_base: str = os.getenv("API_BASE", "http://api:8000")
    batch_size: int = int(os.getenv("EXTRACTOR_BATCH_SIZE", "5"))
