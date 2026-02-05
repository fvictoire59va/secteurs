"""Service de géocodage avec cache Redis."""
import json
import asyncio
from typing import Optional, Tuple
import redis
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut, GeocoderServiceError

from app.config import get_settings


class GeocodingService:
    """Service de géocodage utilisant Nominatim (OpenStreetMap)."""
    
    def __init__(self):
        self.settings = get_settings()
        self.geolocator = Nominatim(
            user_agent="secteur-lmdt-mapper/1.0",
            timeout=10
        )
        self._redis_client = None
    
    @property
    def redis_client(self) -> Optional[redis.Redis]:
        """Connexion Redis lazy."""
        if self._redis_client is None:
            try:
                self._redis_client = redis.Redis(
                    host=self.settings.redis_host,
                    port=self.settings.redis_port,
                    db=self.settings.redis_db,
                    decode_responses=True
                )
                self._redis_client.ping()
            except redis.ConnectionError:
                print("⚠️ Redis non disponible - géocodage sans cache")
                self._redis_client = None
        return self._redis_client
    
    def _get_cache_key(self, ville: str, code_postal: str) -> str:
        """Génère la clé de cache."""
        return f"geocode:{code_postal}:{ville.lower().replace(' ', '_')}"
    
    def _get_from_cache(self, ville: str, code_postal: str) -> Optional[Tuple[float, float]]:
        """Récupère les coordonnées depuis le cache."""
        # Désactiver le cache si configuré
        if not self.settings.cache_enabled:
            return None
        if not self.redis_client:
            return None
        
        key = self._get_cache_key(ville, code_postal)
        cached = self.redis_client.get(key)
        
        if cached:
            data = json.loads(cached)
            return (data["lat"], data["lon"])
        return None
    
    def _save_to_cache(self, ville: str, code_postal: str, lat: float, lon: float):
        """Sauvegarde les coordonnées dans le cache."""
        if not self.settings.cache_enabled:
            return
        if not self.redis_client:
            return
        
        key = self._get_cache_key(ville, code_postal)
        data = json.dumps({"lat": lat, "lon": lon})
        self.redis_client.setex(key, self.settings.cache_ttl, data)
    
    def flush_cache(self):
        """Vide tout le cache Redis."""
        if self.redis_client:
            self.redis_client.flushdb()
            print("🗑️ Cache Redis vidé")
    
    def geocode(self, ville: str, code_postal: str, departement: str = "59") -> Optional[Tuple[float, float]]:
        """
        Géocode une ville française.
        
        Args:
            ville: Nom de la ville
            code_postal: Code postal
            departement: Numéro de département
            
        Returns:
            Tuple (latitude, longitude) ou None si non trouvé
        """
        # Vérifier le cache
        cached = self._get_from_cache(ville, code_postal)
        if cached:
            print(f"✓ Cache hit: {ville}")
            return cached
        
        # Construire la requête
        query = f"{ville}, {code_postal}, France"
        
        try:
            location = self.geolocator.geocode(query, country_codes="fr")
            
            if location:
                lat, lon = location.latitude, location.longitude
                self._save_to_cache(ville, code_postal, lat, lon)
                print(f"✓ Géocodé: {ville} -> ({lat:.4f}, {lon:.4f})")
                return (lat, lon)
            else:
                # Essayer avec juste le nom de la ville et le département
                query_alt = f"{ville}, Nord, France"
                location = self.geolocator.geocode(query_alt, country_codes="fr")
                
                if location:
                    lat, lon = location.latitude, location.longitude
                    self._save_to_cache(ville, code_postal, lat, lon)
                    print(f"✓ Géocodé (alt): {ville} -> ({lat:.4f}, {lon:.4f})")
                    return (lat, lon)
                    
                print(f"✗ Non trouvé: {ville}")
                return None
                
        except (GeocoderTimedOut, GeocoderServiceError) as e:
            print(f"✗ Erreur géocodage {ville}: {e}")
            return None
    
    async def geocode_async(self, ville: str, code_postal: str, departement: str = "59") -> Optional[Tuple[float, float]]:
        """Version asynchrone du géocodage."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.geocode, ville, code_postal, departement)


# Instance singleton
geocoding_service = GeocodingService()
