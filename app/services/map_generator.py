"""Service de génération de cartes."""
import folium
from folium import plugins
from typing import List, Optional, Dict, Any
from pathlib import Path
import json
import httpx
import time

from app.models import Ville, MapConfig, SecteurStats
from app.config import get_settings


# Mapping complet des noms de communes vers leurs codes INSEE (département 59)
# Source: API geo.api.gouv.fr - Codes vérifiés le 04/02/2026
CODES_INSEE_COMPLET = {
    "TRITH SAINT LEGER": "59603",
    "CRESPIN": "59160",
    "LA SENTINELLE": "59564",
    "MAING": "59369",
    "QUAROUBLE": "59479",
    "ONNAING": "59447",
    "ARTRES": "59019",
    "QUERENAING": "59480",
    "SEPMERIES": "59565",
    "AULNOY LEZ VALENCIENNES": "59032",
    "FAMARS": "59221",
    "VALENCIENNES": "59606",
    "MARLY": "59383",
    "SAINT SAULVE": "59544",
    "QUIEVRECHAIN": "59484",
    "CURGIES": "59166",
    "ESTREUX": "59215",
    "MARESCHES": "59381",
    "PRESEAU": "59471",
    "ROMBIES ET MARCHIPONT": "59505",
    "SAULTAIN": "59557",
    "SEBOURG": "59559",
    # Communes supplémentaires pour le Groupe 2
    "ETH": "59217",
    "JENLAIN": "59323",
    "VILLERS POL": "59626",
    "WARGNIES LE GRAND": "59639",
}

# Définition des groupes de communes
GROUPE_1 = [
    "TRITH SAINT LEGER", "CRESPIN", "LA SENTINELLE", "MAING", "QUAROUBLE",
    "ONNAING", "ARTRES", "QUERENAING", "SEPMERIES", "AULNOY LEZ VALENCIENNES",
    "FAMARS", "VALENCIENNES", "MARLY", "SAINT SAULVE", "QUIEVRECHAIN",
    "CURGIES", "ESTREUX", "MARESCHES", "PRESEAU", "ROMBIES ET MARCHIPONT",
    "SAULTAIN", "SEBOURG"
]

# Groupe 2 = Groupe 1 - (Quarouble, Crespin, Quiévrechain) + (Eth, Jenlain, Villers-Pol, Wargnies-le-Grand)
GROUPE_2 = [
    "TRITH SAINT LEGER", "LA SENTINELLE", "MAING",
    "ONNAING", "ARTRES", "QUERENAING", "SEPMERIES", "AULNOY LEZ VALENCIENNES",
    "FAMARS", "VALENCIENNES", "MARLY", "SAINT SAULVE",
    "CURGIES", "ESTREUX", "MARESCHES", "PRESEAU", "ROMBIES ET MARCHIPONT",
    "SAULTAIN", "SEBOURG",
    # Nouvelles communes
    "ETH", "JENLAIN", "VILLERS POL", "WARGNIES LE GRAND"
]

# Dictionnaire des groupes
GROUPES_COMMUNES = {
    1: {"nom": "Secteur 59D - Groupe 1", "communes": GROUPE_1, "description": "22 communes - Secteur original"},
    2: {"nom": "Secteur 59D - Groupe 2", "communes": GROUPE_2, "description": "23 communes - Variante Sud"}
}

def get_codes_insee_for_groupe(groupe_id: int = 1) -> dict:
    """Retourne le dictionnaire des codes INSEE pour un groupe donné."""
    groupe = GROUPES_COMMUNES.get(groupe_id, GROUPES_COMMUNES[1])
    return {nom: CODES_INSEE_COMPLET[nom] for nom in groupe["communes"] if nom in CODES_INSEE_COMPLET}

# Pour compatibilité, CODES_INSEE_59D utilise le Groupe 1 par défaut
CODES_INSEE_59D = get_codes_insee_for_groupe(1)


class MapGeneratorService:
    """Service de génération de cartes interactives avec Folium."""
    
    def __init__(self):
        self.settings = get_settings()
        
        # API Géo pour les contours des communes
        self.geo_api_url = "https://geo.api.gouv.fr/communes"
        
        # Couleurs du thème
        self.colors = {
            "secteur": "#2563eb",       # Bleu principal
            "secteur_fill": "#3b82f6",  # Bleu clair
            "boundary": "#dc2626",       # Rouge pour les limites
            "highlight": "#16a34a",      # Vert pour mise en évidence
            "neighbor": "#9ca3af",       # Gris pour les voisins
            "commune_border": "#1e40af", # Bleu foncé pour bordures communes
            "commune_fill": "#60a5fa"    # Bleu clair pour remplissage
        }
        
        # Cache des contours de communes
        self._commune_cache: Dict[str, Any] = {}
    
    def flush_cache(self):
        """Vide le cache interne des contours de communes."""
        self._commune_cache.clear()
        print("🗑️ Cache des contours vidé")
    
    def create_base_map(self, config: Optional[MapConfig] = None) -> folium.Map:
        """Crée une carte de base."""
        if config is None:
            config = MapConfig()
        
        # Carte avec plusieurs couches de tuiles
        m = folium.Map(
            location=[config.center_lat, config.center_lon],
            zoom_start=config.zoom,
            tiles=None  # On ajoute les tuiles manuellement
        )
        
        # Couches de tuiles
        folium.TileLayer(
            tiles='OpenStreetMap',
            name='OpenStreetMap',
            control=True
        ).add_to(m)
        
        folium.TileLayer(
            tiles='CartoDB positron',
            name='CartoDB Light',
            control=True
        ).add_to(m)
        
        folium.TileLayer(
            tiles='CartoDB dark_matter',
            name='CartoDB Dark',
            control=True
        ).add_to(m)
        
        return m
    
    def add_sector_markers(self, m: folium.Map, villes: List[Ville], groupe_id: int = 1) -> folium.Map:
        """Ajoute les marqueurs des villes du secteur (uniquement les communes du groupe sélectionné)."""
        
        # Obtenir les codes INSEE pour le groupe sélectionné
        codes_insee_groupe = get_codes_insee_for_groupe(groupe_id)
        
        # Groupe de marqueurs pour le clustering
        marker_cluster = plugins.MarkerCluster(
            name="Villes du secteur",
            overlay=True,
            control=True
        )
        
        for ville in villes:
            # Filtrer uniquement les communes du groupe sélectionné
            nom_normalise = ville.nom.upper().strip()
            if nom_normalise not in codes_insee_groupe:
                continue
            if ville.latitude and ville.longitude:
                # Popup avec informations
                popup_html = f"""
                <div style="font-family: Arial, sans-serif; min-width: 200px;">
                    <h4 style="margin: 0 0 10px 0; color: #2563eb;">
                        📍 {ville.nom}
                    </h4>
                    <table style="width: 100%; font-size: 12px;">
                        <tr>
                            <td><strong>Code postal:</strong></td>
                            <td>{ville.code_postal}</td>
                        </tr>
                        <tr>
                            <td><strong>Département:</strong></td>
                            <td>{ville.departement}</td>
                        </tr>
                        <tr>
                            <td><strong>Secteur:</strong></td>
                            <td><span style="background: #2563eb; color: white; 
                                padding: 2px 8px; border-radius: 4px;">
                                {ville.secteur}</span></td>
                        </tr>
                    </table>
                </div>
                """
                
                popup = folium.Popup(popup_html, max_width=300)
                
                # Marqueur personnalisé
                folium.Marker(
                    location=[ville.latitude, ville.longitude],
                    popup=popup,
                    tooltip=ville.nom,
                    icon=folium.Icon(
                        color='blue',
                        icon='building',
                        prefix='fa'
                    )
                ).add_to(marker_cluster)
        
        marker_cluster.add_to(m)
        return m
    
    def get_commune_contour(self, nom_commune: str, code_postal: str) -> Optional[Dict[str, Any]]:
        """
        Récupère le contour GeoJSON d'une commune via l'API geo.api.gouv.fr.
        Utilise le code INSEE pour une meilleure précision.
        
        Args:
            nom_commune: Nom de la commune
            code_postal: Code postal
            
        Returns:
            GeoJSON de la commune ou None
        """
        cache_key = f"{code_postal}_{nom_commune}"
        
        # Vérifier le cache
        if cache_key in self._commune_cache:
            return self._commune_cache[cache_key]
        
        try:
            # Priorité : utiliser le code INSEE si connu
            code_insee = CODES_INSEE_59D.get(nom_commune.upper())
            
            with httpx.Client(timeout=15) as client:
                if code_insee:
                    # Requête directe par code INSEE (plus fiable)
                    url = f"{self.geo_api_url}/{code_insee}"
                    params = {
                        "fields": "nom,code,codesPostaux,centre,contour,surface,population",
                        "format": "json",
                        "geometry": "contour"
                    }
                    
                    response = client.get(url, params=params)
                    
                    if response.status_code == 200:
                        commune = response.json()
                        if commune and "contour" in commune:
                            self._commune_cache[cache_key] = commune
                            print(f"✓ Contour INSEE {code_insee}: {nom_commune}")
                            return commune
                
                # Fallback : recherche par nom et code postal
                params = {
                    "nom": nom_commune,
                    "codePostal": code_postal,
                    "fields": "nom,code,codesPostaux,centre,contour,surface",
                    "format": "json",
                    "geometry": "contour"
                }
                
                response = client.get(self.geo_api_url, params=params)
                
                if response.status_code == 200:
                    communes = response.json()
                    if communes and len(communes) > 0:
                        commune = communes[0]
                        if "contour" in commune:
                            self._commune_cache[cache_key] = commune
                            print(f"✓ Contour trouvé: {nom_commune}")
                            return commune
                
                # Dernier fallback : recherche par nom dans le département
                params_dept = {
                    "nom": nom_commune,
                    "codeDepartement": "59",
                    "fields": "nom,code,codesPostaux,centre,contour,surface",
                    "format": "json", 
                    "geometry": "contour",
                    "boost": "population"
                }
                
                response = client.get(self.geo_api_url, params=params_dept)
                
                if response.status_code == 200:
                    communes = response.json()
                    if communes and len(communes) > 0:
                        # Prendre la commune la plus pertinente
                        for c in communes:
                            if "contour" in c:
                                self._commune_cache[cache_key] = c
                                print(f"✓ Contour (dept): {nom_commune} -> {c.get('nom')}")
                                return c
                        
        except Exception as e:
            print(f"✗ Erreur contour {nom_commune}: {e}")
        
        print(f"✗ Contour non trouvé: {nom_commune}")
        return None
    
    def get_all_commune_contours(self, villes: List[Ville], groupe_id: int = 1) -> List[Dict[str, Any]]:
        """Récupère les contours de toutes les communes du groupe sélectionné."""
        contours = []
        seen_codes = set()  # Éviter les doublons par code INSEE
        
        # Obtenir les codes INSEE pour le groupe sélectionné
        codes_insee_groupe = get_codes_insee_for_groupe(groupe_id)
        
        for ville in villes:
            # Obtenir le code INSEE
            code_insee = codes_insee_groupe.get(ville.nom.upper(), "")
            
            # Éviter les doublons
            if code_insee and code_insee in seen_codes:
                continue
            if code_insee:
                seen_codes.add(code_insee)
            
            contour = self.get_commune_contour(ville.nom, ville.code_postal)
            if contour and "contour" in contour:
                contours.append({
                    "nom": contour.get("nom", ville.nom),
                    "code_postal": ville.code_postal,
                    "secteur": ville.secteur,
                    "contour": contour["contour"],
                    "code_insee": contour.get("code", ""),
                    "surface": contour.get("surface"),
                    "population": contour.get("population")
                })
            
            # Petit délai pour ne pas surcharger l'API
            time.sleep(0.1)
        
        print(f"📍 {len(contours)} contours de communes récupérés")
        return contours
    
    def add_commune_boundaries(self, m: folium.Map, villes: List[Ville], stats: Dict[str, Any] = None, groupe_id: int = 1) -> folium.Map:
        """
        Ajoute les limites administratives réelles des communes du groupe sélectionné.
        
        Args:
            m: Carte Folium
            villes: Liste des villes
            stats: Dictionnaire des statistiques par code INSEE (optionnel)
            groupe_id: ID du groupe de communes (1 ou 2)
        """
        contours = self.get_all_commune_contours(villes, groupe_id=groupe_id)
        
        if not contours:
            print("⚠️ Aucun contour de commune trouvé")
            return m
        
        # Groupe de features pour les communes
        communes_group = folium.FeatureGroup(name="Limites des communes", show=True)
        
        # Couleurs pour différencier les communes
        colors_palette = [
            "#3b82f6", "#10b981", "#8b5cf6", "#f59e0b", 
            "#ef4444", "#06b6d4", "#ec4899", "#84cc16"
        ]
        
        for i, commune_data in enumerate(contours):
            geojson_data = commune_data["contour"]
            nom = commune_data["nom"]
            code_postal = commune_data["code_postal"]
            code_insee = commune_data["code_insee"]
            
            # Récupérer les stats si disponibles
            commune_stats = stats.get(code_insee, {}) if stats else {}
            
            surface = commune_stats.get("surface_ha") or (commune_data.get("surface", 0) / 100 if commune_data.get("surface") else 0)
            population = commune_stats.get("population") or commune_data.get("population", 0)
            foyers = commune_stats.get("foyers_estimes", 0)
            densite = commune_stats.get("densite", 0)
            
            # Couleur alternée pour chaque commune
            fill_color = colors_palette[i % len(colors_palette)]
            
            # Formatage des valeurs
            surface_str = f"{surface:.1f} ha" if surface else "N/A"
            pop_str = f"{population:,}".replace(",", " ") if population else "N/A"
            foyers_str = f"{foyers:,}".replace(",", " ") if foyers else "N/A"
            densite_str = f"{densite:.1f} hab/ha" if densite else "N/A"
            
            popup_html = f"""
            <div style="font-family: Arial, sans-serif; min-width: 220px;">
                <h4 style="margin: 0 0 8px 0; color: #1e40af; border-bottom: 2px solid {fill_color}; padding-bottom: 5px;">
                    🏛️ {nom}
                </h4>
                <table style="width: 100%; font-size: 12px; border-collapse: collapse;">
                    <tr>
                        <td style="padding: 3px 0;"><strong>Code INSEE:</strong></td>
                        <td style="padding: 3px 0;">{code_insee}</td>
                    </tr>
                    <tr>
                        <td style="padding: 3px 0;"><strong>Code postal:</strong></td>
                        <td style="padding: 3px 0;">{code_postal}</td>
                    </tr>
                    <tr style="background: #f0f9ff;">
                        <td style="padding: 3px 0;"><strong>🏠 Foyers:</strong></td>
                        <td style="padding: 3px 0; font-weight: bold; color: #2563eb;">{foyers_str}</td>
                    </tr>
                    <tr>
                        <td style="padding: 3px 0;"><strong>👥 Population:</strong></td>
                        <td style="padding: 3px 0;">{pop_str}</td>
                    </tr>
                    <tr>
                        <td style="padding: 3px 0;"><strong>📐 Surface:</strong></td>
                        <td style="padding: 3px 0;">{surface_str}</td>
                    </tr>
                    <tr>
                        <td style="padding: 3px 0;"><strong>📊 Densité:</strong></td>
                        <td style="padding: 3px 0;">{densite_str}</td>
                    </tr>
                    <tr>
                        <td style="padding: 3px 0;"><strong>Secteur:</strong></td>
                        <td style="padding: 3px 0;">
                            <span style="background: #2563eb; color: white; 
                                padding: 2px 8px; border-radius: 4px;">59D</span>
                        </td>
                    </tr>
                </table>
            </div>
            """
            
            # Style de la commune
            style_func = lambda x, fc=fill_color: {
                "fillColor": fc,
                "color": "#1e3a5f",
                "weight": 2.5,
                "fillOpacity": 0.35,
                "opacity": 1
            }
            
            # Style au survol
            highlight_func = lambda x: {
                "fillColor": "#fbbf24",
                "color": "#b45309",
                "weight": 4,
                "fillOpacity": 0.6
            }
            
            # Ajouter le GeoJSON de la commune
            folium.GeoJson(
                geojson_data,
                name=nom,
                style_function=style_func,
                highlight_function=highlight_func,
                tooltip=folium.Tooltip(
                    f"<b>{nom}</b><br/>Code: {code_insee}",
                    sticky=True
                ),
                popup=folium.Popup(popup_html, max_width=300)
            ).add_to(communes_group)
        
        communes_group.add_to(m)
        return m
    
    def add_sector_outline(self, m: folium.Map, villes: List[Ville], groupe_id: int = 1) -> folium.Map:
        """
        Ajoute le contour global du secteur (union des communes du groupe sélectionné).
        """
        from shapely.geometry import shape
        from shapely.ops import unary_union
        
        contours = self.get_all_commune_contours(villes, groupe_id=groupe_id)
        
        if not contours:
            return m
        
        # Créer les géométries Shapely
        geometries = []
        for commune_data in contours:
            try:
                geom = shape(commune_data["contour"])
                geometries.append(geom)
            except Exception as e:
                print(f"Erreur géométrie {commune_data['nom']}: {e}")
        
        if not geometries:
            return m
        
        # Union de toutes les communes
        try:
            sector_union = unary_union(geometries)
            
            # Nom du groupe
            groupe_nom = GROUPES_COMMUNES.get(groupe_id, {}).get("nom", f"Groupe {groupe_id}")
            
            # Convertir en GeoJSON
            sector_geojson = {
                "type": "Feature",
                "properties": {"name": groupe_nom},
                "geometry": sector_union.__geo_interface__
            }
            
            # Ajouter le contour du secteur
            folium.GeoJson(
                sector_geojson,
                name=f"Contour {groupe_nom}",
                style_function=lambda x: {
                    "fillColor": "transparent",
                    "color": self.colors["boundary"],
                    "weight": 4,
                    "dashArray": "5, 5",
                    "fillOpacity": 0
                },
                tooltip=f"{groupe_nom} - Limites"
            ).add_to(m)
            
            print(f"✓ Contour global du secteur ajouté ({groupe_nom})")
            
        except Exception as e:
            print(f"Erreur union secteur: {e}")
        
        return m

    def add_sector_boundary(self, m: folium.Map, villes: List[Ville]) -> folium.Map:
        """Ajoute le polygone délimitant le secteur (enveloppe convexe)."""
        from shapely.geometry import MultiPoint
        from shapely.ops import unary_union
        
        # Filtrer les villes avec coordonnées
        coords = [(v.longitude, v.latitude) for v in villes 
                  if v.latitude and v.longitude]
        
        if len(coords) < 3:
            return m
        
        # Créer l'enveloppe convexe
        points = MultiPoint(coords)
        hull = points.convex_hull
        
        # Ajouter un buffer pour élargir la zone
        hull_buffered = hull.buffer(0.02)  # ~2km
        
        # Convertir en coordonnées Folium (lat, lon)
        if hull_buffered.geom_type == 'Polygon':
            boundary_coords = [(y, x) for x, y in hull_buffered.exterior.coords]
            
            # Zone du secteur (polygone rempli)
            folium.Polygon(
                locations=boundary_coords,
                color=self.colors["boundary"],
                weight=3,
                fill=True,
                fill_color=self.colors["secteur_fill"],
                fill_opacity=0.15,
                popup="Secteur 59D - Zone d'activité",
                tooltip="Secteur 59D"
            ).add_to(m)
        
        return m
    
    def add_heatmap(self, m: folium.Map, villes: List[Ville]) -> folium.Map:
        """Ajoute une carte de chaleur de la densité."""
        heat_data = [[v.latitude, v.longitude] for v in villes 
                     if v.latitude and v.longitude]
        
        if heat_data:
            plugins.HeatMap(
                heat_data,
                name="Densité",
                min_opacity=0.3,
                radius=25,
                blur=15,
                gradient={0.4: 'blue', 0.65: 'lime', 1: 'red'}
            ).add_to(m)
        
        return m
    
    def add_minimap(self, m: folium.Map) -> folium.Map:
        """Ajoute une mini-carte de situation."""
        minimap = plugins.MiniMap(
            toggle_display=True,
            tile_layer='CartoDB positron',
            position='bottomright',
            width=150,
            height=150
        )
        minimap.add_to(m)
        return m
    
    def add_fullscreen(self, m: folium.Map) -> folium.Map:
        """Ajoute le bouton plein écran."""
        plugins.Fullscreen(
            position='topleft',
            title='Plein écran',
            title_cancel='Quitter le plein écran',
            force_separate_button=True
        ).add_to(m)
        return m
    
    def add_legend(self, m: folium.Map, secteur_id: str, groupe_id: int = 1) -> folium.Map:
        """Ajoute une légende à la carte."""
        groupe_info = GROUPES_COMMUNES.get(groupe_id, GROUPES_COMMUNES[1])
        groupe_nom = groupe_info["nom"]
        groupe_desc = groupe_info["description"]
        
        legend_html = f"""
        <div style="position: fixed; 
                    bottom: 50px; left: 50px; 
                    border: 2px solid grey; 
                    z-index: 9999; 
                    font-size: 14px;
                    background-color: white;
                    padding: 12px 15px;
                    border-radius: 8px;
                    box-shadow: 0 2px 10px rgba(0,0,0,0.2);">
            <h4 style="margin: 0 0 10px 0;">🗺️ {groupe_nom}</h4>
            <p style="margin: 3px 0; font-size: 11px; color: #666;">{groupe_desc}</p>
            <hr style="margin: 8px 0; border: none; border-top: 1px solid #ddd;">
            <p style="margin: 5px 0;">
                <span style="display: inline-block; width: 20px; height: 15px; 
                       background: {self.colors['commune_fill']}; 
                       opacity: 0.6;
                       border: 2px solid {self.colors['commune_border']};
                       vertical-align: middle;">
                </span>
                &nbsp; Communes du secteur
            </p>
            <p style="margin: 5px 0;">
                <span style="display: inline-block; width: 20px; height: 3px; 
                       background: {self.colors['boundary']};
                       border-style: dashed;
                       vertical-align: middle;">
                </span>
                &nbsp; Contour global du secteur
            </p>
            <p style="margin: 5px 0;">
                <i class="fa fa-map-marker" style="color: #2563eb;"></i>
                &nbsp; Centres des communes
            </p>
        </div>
        """
        m.get_root().html.add_child(folium.Element(legend_html))
        return m
    
    def generate_sector_map(
        self, 
        villes: List[Ville],
        config: Optional[MapConfig] = None,
        include_heatmap: bool = False,
        include_boundary: bool = True,
        include_commune_boundaries: bool = True,
        stats: Dict[str, Any] = None,
        groupe_id: int = 1
    ) -> folium.Map:
        """
        Génère une carte complète du secteur avec les limites administratives.
        
        Args:
            villes: Liste des villes du secteur
            config: Configuration de la carte
            include_heatmap: Inclure la carte de chaleur
            include_boundary: Inclure le contour global du secteur
            include_commune_boundaries: Inclure les limites des communes
            stats: Statistiques des communes (foyers, population, etc.)
            groupe_id: ID du groupe de communes (1 ou 2)
        """
        # Calculer le centroïde
        valid_villes = [v for v in villes if v.latitude and v.longitude]
        
        if valid_villes:
            center_lat = sum(v.latitude for v in valid_villes) / len(valid_villes)
            center_lon = sum(v.longitude for v in valid_villes) / len(valid_villes)
            
            if config is None:
                config = MapConfig(center_lat=center_lat, center_lon=center_lon)
            else:
                config.center_lat = center_lat
                config.center_lon = center_lon
        
        # Créer la carte
        m = self.create_base_map(config)
        
        # Ajouter les limites administratives des communes
        if include_commune_boundaries:
            m = self.add_commune_boundaries(m, villes, stats=stats, groupe_id=groupe_id)
        
        # Ajouter le contour global du secteur (union des communes)
        if include_boundary:
            m = self.add_sector_outline(m, villes, groupe_id=groupe_id)
        
        # Ajouter les marqueurs des centres-villes
        m = self.add_sector_markers(m, villes, groupe_id=groupe_id)
        
        if include_heatmap:
            m = self.add_heatmap(m, villes)
        
        # Plugins
        m = self.add_minimap(m)
        m = self.add_fullscreen(m)
        
        # Légende
        secteur_id = villes[0].secteur if villes else "N/A"
        m = self.add_legend(m, secteur_id, groupe_id=groupe_id)
        
        # Contrôle des couches
        folium.LayerControl(position='topright').add_to(m)
        
        return m
    
    def save_map(self, m: folium.Map, filename: str, output_path: str = "output") -> str:
        """Sauvegarde la carte en HTML."""
        Path(output_path).mkdir(parents=True, exist_ok=True)
        filepath = Path(output_path) / filename
        m.save(str(filepath))
        print(f"💾 Carte sauvegardée: {filepath}")
        return str(filepath)
    
    def calculate_stats(self, villes: List[Ville]) -> SecteurStats:
        """Calcule les statistiques du secteur."""
        valid_villes = [v for v in villes if v.latitude and v.longitude]
        
        codes_postaux = set(v.code_postal for v in villes)
        
        if valid_villes:
            centroid_lat = sum(v.latitude for v in valid_villes) / len(valid_villes)
            centroid_lon = sum(v.longitude for v in valid_villes) / len(valid_villes)
        else:
            centroid_lat = 0.0
            centroid_lon = 0.0
        
        return SecteurStats(
            nombre_villes=len(villes),
            nombre_codes_postaux=len(codes_postaux),
            secteur_id=villes[0].secteur if villes else "N/A",
            departement=villes[0].departement if villes else "N/A",
            centroid_lat=centroid_lat,
            centroid_lon=centroid_lon
        )


# Instance singleton
map_generator = MapGeneratorService()
