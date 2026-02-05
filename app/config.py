"""Configuration de l'application."""
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """Paramètres de configuration."""
    
    # Application
    app_name: str = "Secteur LMDT - Cartographie"
    debug: bool = True
    
    # Redis
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    cache_ttl: int = 86400  # 24 heures
    cache_enabled: bool = True  # Désactiver en debug si besoin
    flush_cache_on_startup: bool = True  # Vider le cache au démarrage en debug
    
    # Cartographie
    default_zoom: int = 11
    map_center_lat: float = 50.3518  # Valenciennes
    map_center_lon: float = 3.5253
    
    # Chemins
    data_path: str = "data"
    output_path: str = "output"
    
    class Config:
        env_file = ".env"


@lru_cache()
def get_settings() -> Settings:
    """Récupère les paramètres (avec cache)."""
    return Settings()
