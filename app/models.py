"""Modèles de données Pydantic."""
from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


class Ville(BaseModel):
    """Modèle d'une ville du secteur."""
    code_postal: str
    departement: str
    nom: str
    secteur: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    
    class Config:
        json_schema_extra = {
            "example": {
                "code_postal": "59300",
                "departement": "59",
                "nom": "VALENCIENNES",
                "secteur": "59D",
                "latitude": 50.3518,
                "longitude": 3.5253
            }
        }


class GeoPoint(BaseModel):
    """Point géographique."""
    lat: float
    lon: float
    name: Optional[str] = None


class MapConfig(BaseModel):
    """Configuration de la carte."""
    center_lat: float = Field(default=50.3518, description="Latitude du centre")
    center_lon: float = Field(default=3.5253, description="Longitude du centre")
    zoom: int = Field(default=11, ge=1, le=18, description="Niveau de zoom")
    show_boundaries: bool = Field(default=True, description="Afficher les limites du secteur")
    show_neighbors: bool = Field(default=True, description="Afficher les villes voisines")


class MapStyle(str, Enum):
    """Styles de carte disponibles."""
    OPENSTREETMAP = "OpenStreetMap"
    CARTODBPOSITRON = "CartoDB positron"
    CARTODBDARK = "CartoDB dark_matter"
    STAMENTERRAIN = "Stamen Terrain"


class SecteurStats(BaseModel):
    """Statistiques du secteur."""
    nombre_villes: int
    nombre_codes_postaux: int
    secteur_id: str
    departement: str
    centroid_lat: float
    centroid_lon: float
