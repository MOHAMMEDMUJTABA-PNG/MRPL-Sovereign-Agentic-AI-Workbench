import os
from pathlib import Path
from typing import Any, Dict, Optional
from dotenv import load_dotenv

# Resolve path to backend/.env
backend_dir = Path(__file__).resolve().parent.parent.parent
env_path = backend_dir / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)
else:
    load_dotenv()


class Settings:
    """
    Central configuration loader for MRPL Sovereign AI Backend.
    Reads strictly from environment variables and .env without hardcoded secrets.
    """

    def __init__(self):
        self.POSTGRES_HOST: str = os.getenv("POSTGRES_HOST", "localhost")
        self.POSTGRES_PORT: int = int(os.getenv("POSTGRES_PORT", "5432"))
        self.POSTGRES_DB: str = os.getenv("POSTGRES_DB", "mrpl_vault")
        self.POSTGRES_USER: str = os.getenv("POSTGRES_USER", "postgres")
        self.POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD", "postgres")
        self.POSTGRES_SSLMODE: str = os.getenv("POSTGRES_SSLMODE", "prefer")
        self.DATABASE_URL: Optional[str] = os.getenv("DATABASE_URL")

        self.POSTGRES_CONNECT_TIMEOUT: int = int(os.getenv("POSTGRES_CONNECT_TIMEOUT", "2"))

        self.VECTOR_DIM: int = int(os.getenv("VECTOR_DIM", "384"))
        self.EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

        # Ollama local LLM configuration
        self.OLLAMA_URL: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
        self.OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen3:8b")
        self.OLLAMA_TIMEOUT: int = int(os.getenv("OLLAMA_TIMEOUT", "120"))

        # Optional Local VLM configuration (for industrial drawings/schematics)
        self.ENABLE_VLM: bool = os.getenv("ENABLE_VLM", "false").lower() in ("true", "1", "yes")
        self.OLLAMA_VISION_MODEL: str = os.getenv("OLLAMA_VISION_MODEL", "llama3.2-vision")

        # Hybrid BM25 + pgvector retrieval configuration
        # Set HYBRID_ENABLED=false to use pure pgvector (vector-only fallback)
        self.HYBRID_ENABLED: bool = os.getenv("HYBRID_ENABLED", "true").lower() in ("true", "1", "yes")
        # Semantic weight [0.0=pure BM25, 1.0=pure vector, 0.7=recommended]
        self.HYBRID_ALPHA: float = float(os.getenv("HYBRID_ALPHA", "0.7"))
        # RRF smoothing constant (higher = softer rank penalty)
        self.RRF_K: int = int(os.getenv("RRF_K", "60"))
        # BM25 candidate pool fetched before RRF fusion
        self.HYBRID_BM25_TOP_K: int = int(os.getenv("HYBRID_BM25_TOP_K", "20"))

    @property
    def connection_string(self) -> str:
        """Construct PostgreSQL connection URI dynamically from environment variables."""
        if self.DATABASE_URL:
            return self.DATABASE_URL
        return (
            f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@"
            f"{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
            f"?sslmode={self.POSTGRES_SSLMODE}&connect_timeout={self.POSTGRES_CONNECT_TIMEOUT}"
        )

    @property
    def connection_params(self) -> Dict[str, Any]:
        """Dictionary of connection parameters for direct psycopg connection."""
        return {
            "host": self.POSTGRES_HOST,
            "port": self.POSTGRES_PORT,
            "dbname": self.POSTGRES_DB,
            "user": self.POSTGRES_USER,
            "password": self.POSTGRES_PASSWORD,
            "sslmode": self.POSTGRES_SSLMODE,
            "connect_timeout": self.POSTGRES_CONNECT_TIMEOUT,
        }



settings = Settings()
