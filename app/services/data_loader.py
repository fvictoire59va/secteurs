"""Service de chargement des données."""
import csv
from pathlib import Path
from typing import List
import time

from app.models import Ville
from app.services.geocoding import geocoding_service


class DataLoaderService:
    """Service de chargement et enrichissement des données."""
    
    def __init__(self, data_path: str = "data"):
        self.data_path = Path(data_path)
    
    def load_csv(self, filename: str) -> List[Ville]:
        """
        Charge un fichier CSV de villes.
        
        Format attendu: code_postal,departement,nom,secteur
        """
        filepath = self.data_path / filename
        
        if not filepath.exists():
            # Chercher dans le dossier parent
            filepath = Path(filename)
            if not filepath.exists():
                raise FileNotFoundError(f"Fichier non trouvé: {filename}")
        
        villes = []
        
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            
            for row in reader:
                if len(row) >= 4:
                    ville = Ville(
                        code_postal=row[0].strip(),
                        departement=row[1].strip(),
                        nom=row[2].strip(),
                        secteur=row[3].strip()
                    )
                    villes.append(ville)
        
        print(f"📋 Chargé {len(villes)} villes depuis {filename}")
        return villes
    
    def enrich_with_coordinates(self, villes: List[Ville], delay: float = 1.0) -> List[Ville]:
        """
        Enrichit les villes avec leurs coordonnées GPS.
        
        Args:
            villes: Liste des villes
            delay: Délai entre chaque requête (respect rate limit Nominatim)
        """
        enriched = []
        
        for i, ville in enumerate(villes):
            coords = geocoding_service.geocode(
                ville.nom, 
                ville.code_postal,
                ville.departement
            )
            
            if coords:
                ville.latitude = coords[0]
                ville.longitude = coords[1]
            
            enriched.append(ville)
            
            # Respecter le rate limit de Nominatim (1 req/sec)
            if i < len(villes) - 1:
                time.sleep(delay)
        
        geocoded_count = sum(1 for v in enriched if v.latitude is not None)
        print(f"🌍 Géocodage terminé: {geocoded_count}/{len(enriched)} villes")
        
        return enriched
    
    def get_unique_cities(self, villes: List[Ville]) -> List[Ville]:
        """Retourne les villes uniques (dédoublonnage par nom)."""
        seen = set()
        unique = []
        
        for ville in villes:
            if ville.nom not in seen:
                seen.add(ville.nom)
                unique.append(ville)
        
        return unique


# Instance singleton
data_loader = DataLoaderService()
