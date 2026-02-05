"""Service de récupération des statistiques INSEE des communes."""
import httpx
from typing import Dict, Any, Optional, List
from app.config import get_settings


class StatsService:
    """Service pour récupérer les statistiques des communes via l'API geo.api.gouv.fr."""
    
    def __init__(self):
        self.settings = get_settings()
        self.geo_api_url = "https://geo.api.gouv.fr/communes"
        self._stats_cache: Dict[str, Dict[str, Any]] = {}
    
    def flush_cache(self):
        """Vide le cache des statistiques."""
        self._stats_cache.clear()
        print("🗑️ Cache des statistiques vidé")
    
    def get_commune_stats(self, code_insee: str) -> Optional[Dict[str, Any]]:
        """
        Récupère les statistiques d'une commune par son code INSEE.
        
        Données retournées:
        - population: nombre d'habitants
        - surface: surface en hectares
        - code: code INSEE
        - nom: nom de la commune
        """
        if code_insee in self._stats_cache:
            return self._stats_cache[code_insee]
        
        try:
            with httpx.Client(timeout=10) as client:
                url = f"{self.geo_api_url}/{code_insee}"
                params = {
                    "fields": "nom,code,population,surface,codesPostaux"
                }
                
                response = client.get(url, params=params)
                
                if response.status_code == 200:
                    data = response.json()
                    
                    # Calculer le nombre estimé de foyers
                    # Moyenne française: 2.2 personnes par ménage (INSEE 2021)
                    population = data.get("population", 0)
                    foyers_estimes = int(population / 2.2) if population else 0
                    
                    stats = {
                        "code_insee": data.get("code"),
                        "nom": data.get("nom"),
                        "population": population,
                        "surface_ha": data.get("surface", 0) / 100 if data.get("surface") else 0,
                        "foyers_estimes": foyers_estimes,
                        "codes_postaux": data.get("codesPostaux", []),
                        "densite": round(population / (data.get("surface", 1) / 100), 1) if data.get("surface") else 0
                    }
                    
                    self._stats_cache[code_insee] = stats
                    return stats
                    
        except Exception as e:
            print(f"✗ Erreur stats {code_insee}: {e}")
        
        return None
    
    def get_all_stats(self, codes_insee: List[str]) -> Dict[str, Dict[str, Any]]:
        """Récupère les statistiques de plusieurs communes."""
        results = {}
        
        for code in codes_insee:
            stats = self.get_commune_stats(code)
            if stats:
                results[code] = stats
        
        return results
    
    def get_sector_summary(self, codes_insee: List[str]) -> Dict[str, Any]:
        """Calcule les statistiques agrégées du secteur."""
        all_stats = self.get_all_stats(codes_insee)
        
        if not all_stats:
            return {}
        
        total_population = sum(s.get("population", 0) for s in all_stats.values())
        total_surface = sum(s.get("surface_ha", 0) for s in all_stats.values())
        total_foyers = sum(s.get("foyers_estimes", 0) for s in all_stats.values())
        
        return {
            "nombre_communes": len(all_stats),
            "population_totale": total_population,
            "foyers_estimes_total": total_foyers,
            "surface_totale_ha": round(total_surface, 1),
            "densite_moyenne": round(total_population / total_surface, 1) if total_surface else 0,
            "population_moyenne": round(total_population / len(all_stats)) if all_stats else 0,
            "communes": all_stats
        }


# Instance singleton
stats_service = StatsService()
