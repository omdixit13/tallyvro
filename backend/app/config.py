import os
from pathlib import Path

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://tallyvro:tallyvro@127.0.0.1:5432/tallyvro")
DATA_DIR = Path(os.getenv("TALLYVRO_DATA_DIR", "data")).resolve()
ALLOWED_ORIGINS = tuple(os.getenv("TALLYVRO_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(","))
SECURE_COOKIES = os.getenv("TALLYVRO_SECURE_COOKIES", "0") == "1"
DEMO_PASSWORD = os.getenv("TALLYVRO_DEMO_PASSWORD")
DEMO_EMAIL = "demo@tallyvro.local"
DEMO_DIR = Path(__file__).resolve().parents[1] / "demo"
TIMEZONE = "Asia/Kolkata"
