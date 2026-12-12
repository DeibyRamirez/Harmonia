"""Configuración centralizada con Pydantic Settings - Validación de variables de entorno."""
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración global del sistema. Se carga desde .env automáticamente."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ============================================
    # Ollama Configuration
    # ============================================
    ollama_base_url: str = Field(
        default="http://localhost:11434",
        description="URL base del servidor Ollama",
    )
    ollama_fast_model: str = Field(
        default="ollama/llama3.2:3b",
        description="Modelo rápido para tareas simples (clasificación, extracción)",
    )
    ollama_reasoning_model: str = Field(
        default="ollama/llama3:8b",
        description="Modelo para razonamiento complejo",
    )
    ollama_code_model: str = Field(
        default="ollama/codellama:7b",
        description="Modelo especializado en código",
    )
    ollama_embedding_model: str = Field(
        default="ollama/nomic-embed-text",
        description="Modelo para embeddings (memoria semántica)",
    )

    # Timeouts por tipo de modelo (segundos)
    ollama_timeout_fast: int = Field(default=60, ge=10, le=600)
    ollama_timeout_reasoning: int = Field(default=180, ge=30, le=1200)
    ollama_timeout_code: int = Field(default=300, ge=60, le=1800)

    # ============================================
    # Cloud LLM API keys (opcional; alternativa a la UI)
    # ============================================
    openai_api_key: str = Field(default="", description="API key de OpenAI")
    anthropic_api_key: str = Field(default="", description="API key de Anthropic")
    nvidia_api_key: str = Field(default="", description="API key de NVIDIA NIM")
    opencode_api_key: str = Field(default="", description="API key de OpenCode Go/Console")
    custom_llm_api_key: str = Field(default="", description="API key custom OpenAI-compatible")

    # ============================================
    # API Server
    # ============================================
    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000, ge=1000, le=65535)
    api_reload: bool = Field(default=False)

    # ============================================
    # Database
    # ============================================
    database_url: str = Field(
        default="sqlite+aiosqlite:///./data/sistema_agentes.db",
        description="URL de conexión SQLAlchemy async",
    )

    # ============================================
    # Logging
    # ============================================
    log_level: str = Field(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")
    log_format: str = Field(default="json", pattern="^(json|text)$")

    # ============================================
    # MCP Servers (Feature Flags)
    # ============================================
    mcp_filesystem_enabled: bool = Field(default=True)
    mcp_filesystem_path: str = Field(default=".")
    mcp_git_enabled: bool = Field(default=True)
    mcp_git_repo_path: str = Field(default=".")
    mcp_sqlite_enabled: bool = Field(default=True)
    mcp_sqlite_db_path: str = Field(default="./data/sistema_agentes.db")
    mcp_http_enabled: bool = Field(default=True)
    mcp_docker_enabled: bool = Field(default=False)
    mcp_servers_path: str = Field(
        default="./data/mcp_servers.json",
        description="Archivo local con los servidores MCP registrados desde la UI",
    )

    # ============================================
    # CrewAI Settings
    # ============================================
    crew_memory_enabled: bool = Field(
        default=False,
        description="Memoria ChromaDB (requiere CHROMA_OPENAI_API_KEY; usar memoria SQLite)",
    )
    crew_cache_enabled: bool = Field(default=True)
    crew_max_rpm: int = Field(default=10, ge=1, le=100)
    crew_verbose: bool = Field(default=True)

    # ============================================
    # Crew Pool & Scheduler (Fase 2)
    # ============================================
    crew_pool_max_concurrent: int = Field(
        default=2,
        ge=1,
        le=8,
        description="Máximo de crews simultáneos (protección de RAM en CPU)",
    )
    scheduler_enabled: bool = Field(default=True, description="Habilitar CrewScheduler")
    scheduler_poll_seconds: float = Field(
        default=1.0, ge=0.1, le=60.0, description="Intervalo de polling del scheduler"
    )
    mcp_auto_start: bool = Field(
        default=False,
        description="Iniciar servidores MCP automáticamente al arrancar la API",
    )

    # ============================================
    # Computed Properties
    # ============================================
    @property
    def data_dir(self) -> Path:
        """Directorio de datos persistentes."""
        path = Path("./data")
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def outputs_dir(self) -> Path:
        """Directorio de outputs de crews."""
        path = Path("./outputs")
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def logs_dir(self) -> Path:
        """Directorio de logs."""
        path = Path("./logs")
        path.mkdir(parents=True, exist_ok=True)
        return path

    # ============================================
    # Validators
    # ============================================
    @field_validator("ollama_base_url")
    @classmethod
    def validate_ollama_url(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("OLLAMA_BASE_URL debe empezar con http:// o https://")
        return v.rstrip("/")

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        if v.startswith("sqlite") and "///" in v:
            # Asegurar que el directorio existe para SQLite
            db_path = v.split("///")[1]
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Singleton para Settings - Cacheado para performance."""
    return Settings()


# Instancia global (importable directamente)
settings = get_settings()