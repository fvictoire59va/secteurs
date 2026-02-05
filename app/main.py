"""Point d'entrée de l'application FastAPI."""
from fastapi import FastAPI, HTTPException, BackgroundTasks, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from pathlib import Path
from typing import List, Optional, Dict, Any
import json

from app.config import get_settings
from app.models import Ville, MapConfig, SecteurStats
from app.services.data_loader import data_loader
from app.services.map_generator import map_generator, CODES_INSEE_59D, CODES_INSEE_COMPLET, GROUPES_COMMUNES, get_codes_insee_for_groupe
from app.services.geocoding import geocoding_service
from app.services.stats_service import stats_service

# Configuration
settings = get_settings()

# Groupe actuellement sélectionné (1 par défaut)
_current_groupe_id: int = 1

# Application FastAPI
app = FastAPI(
    title=settings.app_name,
    description="API de cartographie du secteur d'activité LMDT",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Stockage en mémoire des villes chargées
_loaded_villes: List[Ville] = []
# Cache des statistiques
_cached_stats: Dict[str, Any] = {}

# Créer les dossiers nécessaires
Path("output").mkdir(exist_ok=True)
Path("static").mkdir(exist_ok=True)

# Monter les fichiers statiques
app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/output", StaticFiles(directory="output"), name="output")


# Villes supplémentaires pour le Groupe 2 (coordonnées officielles via geo.api.gouv.fr)
VILLES_GROUPE_2_SUPPLEMENTAIRES = {
    "ETH": {"code_postal": "59144", "lat": 50.3245, "lon": 3.6682},
    "JENLAIN": {"code_postal": "59144", "lat": 50.3068, "lon": 3.6312},
    "VILLERS POL": {"code_postal": "59530", "lat": 50.2897, "lon": 3.6187},
    "WARGNIES LE GRAND": {"code_postal": "59144", "lat": 50.3075, "lon": 3.6653}
}


async def enrich_villes_for_groupe(villes: List[Ville], groupe_id: int) -> List[Ville]:
    """
    Enrichit la liste des villes avec les communes du groupe sélectionné.
    Pour le Groupe 2, retire Quarouble, Crespin, Quiévrechain et ajoute les nouvelles communes.
    """
    # Obtenir les codes INSEE du groupe
    codes_insee_groupe = get_codes_insee_for_groupe(groupe_id)
    noms_groupe = {nom.upper() for nom in codes_insee_groupe.keys()}
    
    # Filtrer les villes pour ne garder que celles du groupe
    enriched = [v for v in villes if v.nom.upper() in noms_groupe]
    existing_noms = {v.nom.upper() for v in enriched}
    
    # Pour le Groupe 2, ajouter les villes supplémentaires si pas déjà présentes
    if groupe_id == 2:
        for nom, info in VILLES_GROUPE_2_SUPPLEMENTAIRES.items():
            if nom not in existing_noms:
                ville = Ville(
                    code_postal=info["code_postal"],
                    departement="59",
                    nom=nom,
                    secteur="59D",
                    latitude=info["lat"],
                    longitude=info["lon"]
                )
                enriched.append(ville)
                print(f"✓ Ajouté ville supplémentaire: {nom}")
    
    return enriched


@app.on_event("startup")
async def startup_event():
    """Chargement initial des données au démarrage."""
    global _loaded_villes
    
    try:
        # Vider le cache au démarrage si configuré (mode debug)
        if settings.debug and settings.flush_cache_on_startup:
            geocoding_service.flush_cache()
            map_generator.flush_cache()
        
        # Charger le fichier CSV
        csv_file = Path("Secteur 59D.csv")
        if not csv_file.exists():
            csv_file = Path("data/Secteur 59D.csv")
        
        if csv_file.exists():
            _loaded_villes = data_loader.load_csv(str(csv_file))
            # Dédoublonner
            _loaded_villes = data_loader.get_unique_cities(_loaded_villes)
            # Enrichir avec coordonnées
            _loaded_villes = data_loader.enrich_with_coordinates(_loaded_villes)
            print(f"✅ {len(_loaded_villes)} villes chargées au démarrage")
        else:
            print("⚠️ Fichier CSV non trouvé - utiliser l'API pour charger les données")
            
    except Exception as e:
        print(f"❌ Erreur au démarrage: {e}")


@app.get("/", response_class=HTMLResponse)
async def root(groupe: int = Query(default=1, ge=1, le=2), refresh: bool = Query(default=False)):
    """Page d'accueil avec la carte."""
    global _current_groupe_id
    _current_groupe_id = groupe
    
    map_file = Path(f"output/secteur_map_groupe_{groupe}.html")
    
    # Regénérer la carte si elle n'existe pas, si refresh=True, ou si on change de groupe
    if (not map_file.exists() or refresh) and _loaded_villes:
        codes_insee = list(get_codes_insee_for_groupe(groupe).values())
        stats_summary = stats_service.get_sector_summary(codes_insee)
        _cached_stats.update(stats_summary.get("communes", {}))
        
        # Enrichir les villes supplémentaires du groupe 2 si nécessaire
        enriched_villes = await enrich_villes_for_groupe(_loaded_villes, groupe)
        
        m = map_generator.generate_sector_map(enriched_villes, stats=_cached_stats, groupe_id=groupe)
        map_generator.save_map(m, f"secteur_map_groupe_{groupe}.html")
    
    if map_file.exists():
        # Lire le contenu de la carte et injecter le panneau de contrôle
        with open(map_file, 'r', encoding='utf-8') as f:
            map_content = f.read()
        
        # Obtenir les infos du groupe
        groupe_info = GROUPES_COMMUNES.get(groupe, GROUPES_COMMUNES[1])
        
        # Injecter le panneau de contrôle dans la carte
        selected_1 = "selected" if groupe == 1 else ""
        selected_2 = "selected" if groupe == 2 else ""
        groupe_desc = groupe_info["description"]
        
        control_panel = f'''
        <div id="control-panel" style="
            position: fixed;
            top: 10px;
            right: 220px;
            z-index: 10000;
            background: white;
            padding: 15px;
            border-radius: 8px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.2);
            font-family: Arial, sans-serif;
            max-width: 300px;
        ">
            <h4 style="margin: 0 0 10px 0; color: #2563eb;">📊 Statistiques du secteur</h4>
            
            <!-- Sélecteur de groupe -->
            <div style="margin-bottom: 12px; padding: 10px; background: #f0f9ff; border-radius: 5px;">
                <label style="font-size: 12px; font-weight: bold; display: block; margin-bottom: 5px;">
                    🏘️ Sélection du groupe :
                </label>
                <select id="groupe-select" onchange="changeGroupe(this.value)" style="
                    width: 100%;
                    padding: 8px;
                    border: 1px solid #2563eb;
                    border-radius: 5px;
                    font-size: 13px;
                    cursor: pointer;
                    background: white;
                ">
                    <option value="1" {selected_1}>Groupe 1 - 22 communes (original)</option>
                    <option value="2" {selected_2}>Groupe 2 - 23 communes (variante Sud)</option>
                </select>
                <p style="font-size: 10px; color: #666; margin: 5px 0 0 0;">
                    {groupe_desc}
                </p>
            </div>
            
            <div id="stats-summary" style="font-size: 12px; margin-bottom: 10px;">
                <p style="margin: 5px 0;">Cliquez sur "Actualiser" pour charger les statistiques des foyers.</p>
            </div>
            <button onclick="refreshStats()" style="
                background: #2563eb;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 5px;
                cursor: pointer;
                font-size: 13px;
                width: 100%;
            ">
                🔄 Actualiser les statistiques
            </button>
            <p style="font-size: 10px; color: #666; margin-top: 8px;">
                Les stats de foyers apparaîtront dans les infobulles.
            </p>
        </div>
        
        <script>
        function changeGroupe(groupeId) {{
            window.location.href = '/?groupe=' + groupeId + '&refresh=true';
        }}
        
        async function refreshStats() {{
            const btn = document.querySelector('#control-panel button');
            const summary = document.getElementById('stats-summary');
            const groupeId = document.getElementById('groupe-select').value;
            
            btn.disabled = true;
            btn.textContent = '⏳ Chargement...';
            summary.innerHTML = '<p style="color: #666;">Récupération des données INSEE...</p>';
            
            try {{
                const response = await fetch('/api/stats/refresh?groupe=' + groupeId, {{ method: 'POST' }});
                const data = await response.json();
                
                if (data.status === 'success') {{
                    const stats = data.stats_summary;
                    summary.innerHTML = `
                        <table style="width: 100%; font-size: 12px;">
                            <tr>
                                <td>🏘️ <strong>Foyers:</strong></td>
                                <td style="text-align: right; font-weight: bold; color: #2563eb;">
                                    ${{stats.foyers_estimes_total.toLocaleString('fr-FR')}}
                                </td>
                            </tr>
                            <tr>
                                <td>👥 <strong>Population:</strong></td>
                                <td style="text-align: right;">${{stats.population_totale.toLocaleString('fr-FR')}}</td>
                            </tr>
                            <tr>
                                <td>🏛️ <strong>Communes:</strong></td>
                                <td style="text-align: right;">${{stats.nombre_communes}}</td>
                            </tr>
                            <tr>
                                <td>📐 <strong>Surface:</strong></td>
                                <td style="text-align: right;">${{stats.surface_totale_ha.toLocaleString('fr-FR')}} ha</td>
                            </tr>
                        </table>
                        <p style="color: green; font-size: 11px; margin-top: 8px;">
                            ✅ Carte mise à jour ! Rechargez la page pour voir les infobulles.
                        </p>
                    `;
                    btn.textContent = '✅ Terminé - Recharger la page';
                    btn.onclick = () => location.reload();
                }} else {{
                    throw new Error(data.message || 'Erreur');
                }}
            }} catch (error) {{
                summary.innerHTML = `<p style="color: red;">❌ Erreur: ${{error.message}}</p>`;
                btn.textContent = '🔄 Réessayer';
                btn.disabled = false;
            }}
        }}
        </script>
        '''
        
        # Injecter avant la balise </body>
        map_content = map_content.replace('</body>', control_panel + '</body>')
        
        return HTMLResponse(content=map_content)
    
    # Générer la carte si elle n'existe pas
    if _loaded_villes:
        # Enrichir les villes pour le groupe sélectionné
        enriched_villes = await enrich_villes_for_groupe(_loaded_villes, groupe)
        
        # Récupérer les stats au premier chargement
        codes_insee = list(get_codes_insee_for_groupe(groupe).values())
        stats_summary = stats_service.get_sector_summary(codes_insee)
        _cached_stats.update(stats_summary.get("communes", {}))
        
        m = map_generator.generate_sector_map(enriched_villes, stats=_cached_stats, groupe_id=groupe)
        map_generator.save_map(m, f"secteur_map_groupe_{groupe}.html")
        return FileResponse(map_file)
    
    return HTMLResponse(content="""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Secteur LMDT - Cartographie</title>
        <style>
            body { font-family: Arial, sans-serif; margin: 40px; }
            .container { max-width: 800px; margin: 0 auto; }
            h1 { color: #2563eb; }
            .btn { 
                background: #2563eb; 
                color: white; 
                padding: 10px 20px; 
                text-decoration: none;
                border-radius: 5px;
                display: inline-block;
                margin: 10px 5px;
            }
            .btn:hover { background: #1d4ed8; }
        </style>
    </head>
    <body>
        <div class="container">
            <h1>🗺️ Secteur LMDT - Cartographie</h1>
            <p>Bienvenue sur l'application de cartographie du secteur d'activité.</p>
            <p>
                <a href="/docs" class="btn">📚 Documentation API</a>
                <a href="/api/generate-map" class="btn">🗺️ Générer la carte</a>
                <a href="/api/stats/foyers" class="btn">📊 Stats foyers</a>
                <a href="/api/villes" class="btn">📋 Liste des villes</a>
            </p>
        </div>
    </body>
    </html>
    """)


@app.get("/api/villes", response_model=List[Ville])
async def get_villes():
    """Récupère la liste des villes du secteur."""
    return _loaded_villes


@app.get("/api/stats", response_model=SecteurStats)
async def get_stats():
    """Récupère les statistiques du secteur."""
    if not _loaded_villes:
        raise HTTPException(status_code=404, detail="Aucune ville chargée")
    return map_generator.calculate_stats(_loaded_villes)


@app.get("/api/stats/foyers")
async def get_foyers_stats():
    """
    Récupère les statistiques détaillées des foyers par commune.
    
    Retourne pour chaque commune:
    - Nombre de foyers estimé (basé sur population / 2.2)
    - Population
    - Surface
    - Densité
    """
    global _cached_stats
    
    if not _loaded_villes:
        raise HTTPException(status_code=404, detail="Aucune ville chargée")
    
    # Récupérer les codes INSEE du groupe actuel
    codes_insee = list(get_codes_insee_for_groupe(_current_groupe_id).values())
    
    # Récupérer les statistiques
    stats_summary = stats_service.get_sector_summary(codes_insee)
    _cached_stats.update(stats_summary.get("communes", {}))
    
    print(f"📊 Statistiques récupérées pour {len(codes_insee)} communes (Groupe {_current_groupe_id})")
    
    return stats_summary


@app.get("/api/stats/foyers/{groupe_id}")
async def get_foyers_stats_by_groupe(groupe_id: int):
    """
    Récupère les statistiques détaillées des foyers par commune pour un groupe spécifique.
    """
    if groupe_id not in GROUPES_COMMUNES:
        raise HTTPException(status_code=400, detail="Groupe invalide (1 ou 2)")
    
    codes_insee = list(get_codes_insee_for_groupe(groupe_id).values())
    stats_summary = stats_service.get_sector_summary(codes_insee)
    
    return stats_summary


@app.get("/api/groupes")
async def get_groupes():
    """Retourne la liste des groupes disponibles avec leurs communes."""
    result = {}
    for groupe_id, info in GROUPES_COMMUNES.items():
        codes = get_codes_insee_for_groupe(groupe_id)
        result[groupe_id] = {
            "nom": info["nom"],
            "description": info["description"],
            "communes": list(codes.keys()),
            "nb_communes": len(codes)
        }
    return result


@app.post("/api/stats/refresh")
async def refresh_stats(groupe: int = Query(default=1, ge=1, le=2)):
    """
    Rafraîchit les statistiques des communes et regénère la carte avec les données à jour.
    """
    global _cached_stats, _current_groupe_id
    _current_groupe_id = groupe
    
    if not _loaded_villes:
        raise HTTPException(status_code=404, detail="Aucune ville chargée")
    
    # Vider le cache des stats
    stats_service.flush_cache()
    
    # Récupérer les codes INSEE du groupe sélectionné
    codes_insee = list(get_codes_insee_for_groupe(groupe).values())
    
    # Récupérer les nouvelles statistiques
    stats_summary = stats_service.get_sector_summary(codes_insee)
    _cached_stats.update(stats_summary.get("communes", {}))
    
    # Enrichir les villes pour le groupe
    enriched_villes = await enrich_villes_for_groupe(_loaded_villes, groupe)
    
    # Regénérer la carte avec les stats
    config = MapConfig(zoom=11)
    m = map_generator.generate_sector_map(
        enriched_villes,
        config=config,
        include_heatmap=False,
        include_boundary=True,
        include_commune_boundaries=True,
        stats=_cached_stats,
        groupe_id=groupe
    )
    
    map_generator.save_map(m, f"secteur_map_groupe_{groupe}.html")
    
    print(f"📊 Statistiques rafraîchies et carte regénérée (Groupe {groupe})")
    
    return {
        "status": "success",
        "message": f"Statistiques du Groupe {groupe} rafraîchies et carte mise à jour",
        "stats_summary": {
            "nombre_communes": stats_summary.get("nombre_communes", 0),
            "population_totale": stats_summary.get("population_totale", 0),
            "foyers_estimes_total": stats_summary.get("foyers_estimes_total", 0),
            "surface_totale_ha": stats_summary.get("surface_totale_ha", 0)
        }
    }


@app.get("/api/generate-map")
async def generate_map(
    groupe: int = Query(default=1, ge=1, le=2),
    include_heatmap: bool = False,
    include_boundary: bool = True,
    include_commune_boundaries: bool = True,
    include_stats: bool = True,
    zoom: int = 11
):
    """
    Génère une nouvelle carte du secteur avec les limites administratives.
    
    - **groupe**: Groupe de communes (1 ou 2)
    - **include_heatmap**: Afficher la carte de chaleur
    - **include_boundary**: Afficher le contour global du secteur
    - **include_commune_boundaries**: Afficher les limites de chaque commune
    - **include_stats**: Inclure les statistiques de foyers dans les infobulles
    """
    global _cached_stats, _current_groupe_id
    _current_groupe_id = groupe
    
    if not _loaded_villes:
        raise HTTPException(status_code=404, detail="Aucune ville chargée")
    
    # Enrichir les villes pour le groupe
    enriched_villes = await enrich_villes_for_groupe(_loaded_villes, groupe)
    
    # Récupérer les stats si demandé
    stats = None
    if include_stats:
        codes_insee = list(get_codes_insee_for_groupe(groupe).values())
        stats_summary = stats_service.get_sector_summary(codes_insee)
        _cached_stats.update(stats_summary.get("communes", {}))
        stats = _cached_stats
    
    config = MapConfig(zoom=zoom)
    m = map_generator.generate_sector_map(
        enriched_villes,
        config=config,
        include_heatmap=include_heatmap,
        include_boundary=include_boundary,
        include_commune_boundaries=include_commune_boundaries,
        stats=stats,
        groupe_id=groupe
    )
    
    filepath = map_generator.save_map(m, f"secteur_map_groupe_{groupe}.html")
    
    groupe_info = GROUPES_COMMUNES.get(groupe, {})
    
    return {
        "status": "success",
        "message": f"Carte générée pour {groupe_info.get('nom', f'Groupe {groupe}')}",
        "map_url": f"/output/secteur_map_groupe_{groupe}.html",
        "villes_count": len(_loaded_villes),
        "stats_included": include_stats
    }


@app.post("/api/villes/reload")
async def reload_villes(background_tasks: BackgroundTasks):
    """Recharge les données depuis le fichier CSV."""
    global _loaded_villes
    
    try:
        csv_file = Path("Secteur 59D.csv")
        if not csv_file.exists():
            csv_file = Path("data/Secteur 59D.csv")
        
        _loaded_villes = data_loader.load_csv(str(csv_file))
        _loaded_villes = data_loader.get_unique_cities(_loaded_villes)
        _loaded_villes = data_loader.enrich_with_coordinates(_loaded_villes)
        
        return {
            "status": "success",
            "villes_count": len(_loaded_villes)
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/export/geojson")
async def export_geojson():
    """Exporte les données au format GeoJSON."""
    if not _loaded_villes:
        raise HTTPException(status_code=404, detail="Aucune ville chargée")
    
    features = []
    for ville in _loaded_villes:
        if ville.latitude and ville.longitude:
            feature = {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [ville.longitude, ville.latitude]
                },
                "properties": {
                    "nom": ville.nom,
                    "code_postal": ville.code_postal,
                    "departement": ville.departement,
                    "secteur": ville.secteur
                }
            }
            features.append(feature)
    
    geojson = {
        "type": "FeatureCollection",
        "features": features
    }
    
    return geojson


@app.get("/health")
async def health_check():
    """Vérification de l'état de l'application."""
    return {
        "status": "healthy",
        "villes_loaded": len(_loaded_villes),
        "version": "1.0.0"
    }
