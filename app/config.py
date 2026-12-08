from dataclasses import dataclass, field
from pathlib import Path
import os

@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv('ACQ_DATA_DIR', '.data')))
    model_base_url: str = field(default_factory=lambda: os.getenv('ACQ_MODEL_BASE_URL', 'http://127.0.0.1:8120/v1'))
    model_id: str = field(default_factory=lambda: os.getenv('ACQ_MODEL_ID', 'Qwen/Qwen3.6-27B'))
    model_timeout: float = field(default_factory=lambda: float(os.getenv('ACQ_MODEL_TIMEOUT', '180')))
    model_api_key: str = field(default_factory=lambda: os.getenv('ACQ_MODEL_API_KEY', ''))
    access_key: str = field(default_factory=lambda: os.getenv('ACQ_ACCESS_KEY', ''))
    secure_cookie: bool = field(default_factory=lambda: os.getenv('ACQ_SECURE_COOKIE') == '1')
