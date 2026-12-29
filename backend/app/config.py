# pyrefly: ignore [missing-import]
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    secret_key: str = "dev-secret-key-change-in-production"
    
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_db_url: str = ""
    
    neon_database_url: str = ""
    
    upstash_redis_rest_url: str = ""
    upstash_redis_rest_token: str = ""
    
    # Global keys (loaded dynamically from .env)
    groq_api_key: str = ""
    mistral_api_key: str = ""
    gemini_api_key: str = ""
    openrouter_api_key: str = ""

    # Per-Agent dedicated keys (loaded dynamically from .env)
    mistral_agent_a_key: str = ""
    mistral_agent_p_key: str = ""
    mistral_agent_s_key: str = ""
    groq_agent_b_key: str = ""
    groq_dvs_key: str = ""
    agent_a_groq_api_key: str | None = None
    agent_b_groq_api_key: str | None = None
    agent_p_groq_api_key: str | None = None
    agent_dvs_groq_api_key: str | None = None
    agent_s_groq_api_key: str | None = None
    gcd_groq_api_key: str | None = None
    judge_groq_api_key: str | None = None
    
    # Model selections (Groq-primary across all agents)
    agent_a_model: str = "openai/gpt-oss-20b"
    agent_b_model: str = "openai/gpt-oss-20b"
    agent_p_model: str = "openai/gpt-oss-20b"
    fallback_model: str = "openai/gpt-oss-safeguard-20b"
    
    session_ttl_minutes: int = 30

settings = Settings()
