# 🗺️ Secteur LMDT - Cartographie Interactive

Application de cartographie interactive pour visualiser votre secteur d'activité (Secteur 59D - Région Valenciennoise).

## 🚀 Fonctionnalités

- **Carte interactive** avec Folium/Leaflet
- **Géocodage automatique** des villes via OpenStreetMap (Nominatim)
- **Cache Redis** pour optimiser les performances
- **API REST** avec FastAPI
- **Export GeoJSON** pour intégration externe
- **Visualisations** : marqueurs, heatmap, limites du secteur

## 📋 Prérequis

- Docker & Docker Compose
- Git

## 🛠️ Installation & Démarrage

### 1. Cloner et configurer

```bash
# Copier la configuration
cp .env.example .env
```

### 2. Démarrer avec Docker

```bash
# Construire et démarrer les services
docker-compose up --build

# Ou en arrière-plan
docker-compose up -d --build
```

### 3. Accéder à l'application

- **Carte interactive** : http://localhost:8000
- **Documentation API** : http://localhost:8000/docs
- **API ReDoc** : http://localhost:8000/redoc

## 📁 Structure du projet

```
.
├── app/
│   ├── __init__.py
│   ├── main.py              # Point d'entrée FastAPI
│   ├── config.py            # Configuration
│   ├── models.py            # Modèles Pydantic
│   └── services/
│       ├── geocoding.py     # Service de géocodage
│       ├── data_loader.py   # Chargement des données
│       └── map_generator.py # Génération des cartes
├── data/                    # Données CSV
├── output/                  # Cartes générées
├── static/                  # Fichiers statiques
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── README.md
```

## 🔌 API Endpoints

| Méthode | Endpoint | Description |
|---------|----------|-------------|
| GET | `/` | Page d'accueil avec carte |
| GET | `/api/villes` | Liste des villes |
| GET | `/api/stats` | Statistiques du secteur |
| GET | `/api/generate-map` | Génère une nouvelle carte |
| POST | `/api/villes/reload` | Recharge les données |
| GET | `/api/export/geojson` | Export GeoJSON |
| GET | `/health` | État de l'application |

## 🎨 Personnalisation

### Ajouter des villes

Modifier le fichier `Secteur 59D.csv` avec le format :
```csv
code_postal,departement,nom,secteur
59300,59,VALENCIENNES,59D
```

### Changer le style de carte

Les styles disponibles :
- OpenStreetMap
- CartoDB positron (clair)
- CartoDB dark_matter (sombre)

## 🐳 Commandes Docker utiles

```bash
# Voir les logs
docker-compose logs -f app

# Redémarrer l'application
docker-compose restart app

# Arrêter tous les services
docker-compose down

# Reconstruire après modifications
docker-compose up --build -d
```

## 📊 Technologies utilisées

| Composant | Technologie |
|-----------|-------------|
| Backend | FastAPI 0.109 |
| Cartographie | Folium 0.15 |
| Géospatial | GeoPandas, Shapely |
| Géocodage | Geopy (Nominatim) |
| Cache | Redis 7 |
| Container | Docker |

## 📝 Licence

MIT License

---

Développé pour la gestion du **Secteur 59D** - Région Valenciennoise 🏭
