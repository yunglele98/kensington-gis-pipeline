# Kensington-Chinatown GIS Pipeline

A comprehensive spatial data pipeline for Kensington Market and Chinatown, Toronto. Transforms raw GIS data into an interactive web interface with analytics, mapping, and export capabilities.

**Status:** ✅ Complete (Phases 1-6)
**Live Demo:** http://localhost:5000 (local)
**CRS:** EPSG:2952 (NAD83 Ontario MTM Zone 10)
**Data:** 13.8M+ features across 75 spatial tables

---

## 📊 Project Overview

### Phase 1: Reprojection ✅
- 75 shapefiles reprojected from WGS84 to EPSG:2952
- Output: 12 GB in `02_WORKING/01_MTM10_STAGED_SHP/`

### Phase 2: SQLite Migration ✅
- 75 spatial tables in KENSINGTON_PROD.sqlite
- 13.8M+ records with WKT geometry
- Database size: 11.57 GB

### Phase 3: Analytical Views ✅
- 6 SQL views with sub-100ms query performance

### Phase 4: BI Dashboard ✅
- Interactive Plotly charts
- Standalone HTML report (14 KB)

### Phase 5: Web Interface ✅
- Flask web app (dashboard, data browser, map, analytics)
- 4 interactive pages, responsive design

### Phase 6: Data Exports ✅
- CSV, GeoJSON, Shapefile exports
- API endpoints for programmatic access

---

## 🚀 Quick Start

```bash
# Clone & setup
git clone https://github.com/yunglele98/kensington-gis-pipeline.git
cd kensington-gis-pipeline
pip install -r requirements.txt

# Run web app
python app.py

# Open http://localhost:5000
```

---

## 📁 Project Structure

```
kensington-gis-pipeline/
├── app.py                          # Flask web app (330+ lines)
├── generate_dashboard.py           # Plotly dashboard
├── reproject_to_mtm10.py          # Reprojection (Phase 1)
├── requirements.txt                # Dependencies
├── README.md                       # This file
├── LICENSE                         # MIT
├── docs/                          # Documentation
├── tests/                         # Testing guidelines
└── 02_WORKING/                    # Data & outputs
    ├── 01_MTM10_STAGED_SHP/      # Phase 1 (12 GB)
    ├── 04_SQL_DATABASE/          # Database
    └── 05_ANALYSIS_OUTPUTS/      # Dashboard
```

---

## 🌐 Web Interface

| Page | URL | Features |
|------|-----|----------|
| **Dashboard** | `/` | Plotly charts, stats |
| **Data Browser** | `/data` | Table explorer, exports |
| **Map View** | `/map` | Interactive Leaflet map |
| **Analytics** | `/analytics` | Detailed analysis |

---

## 📤 Data Exports

**CSV** — All tables, up to 10k rows
```
GET /export/csv/<table_name>?limit=5000
```

**GeoJSON** — Spatial tables with geometry
```
GET /export/geojson/<table_name>?limit=1000
```

**Shapefile** — ESRI format (zipped)
```
GET /export/shapefile/<table_name>?limit=500
```

---

## 📊 Database

**Location:** `02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite`

**Tables:** 75 spatial tables
**Views:** 6 analytical views
**Features:** 13.8M+ records
**CRS:** EPSG:2952 (NAD83 Ontario MTM Zone 10)
**Size:** 11.57 GB

---

## 🛠️ Tech Stack

- **Backend:** Flask 3.0+
- **Data:** SQLite, Pandas, GeoPandas
- **Viz:** Plotly, Leaflet.js
- **Geometry:** WKT, GeoJSON, Shapefile
- **CRS:** EPSG:2952

---

## 📈 Key Statistics

| Metric | Value |
|--------|-------|
| Total Features | 13.8M+ |
| Spatial Tables | 75 |
| Views | 6 |
| Database Size | 11.57 GB |
| Buildings | 3.06M |
| Road Segments | 1.51M |
| Land Use Features | 379K |

---

## 🔧 Development

```bash
# Start dev server (debug mode)
python app.py

# Regenerate dashboard
python generate_dashboard.py

# Check database
sqlite3 02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite ".tables"
```

---

## 📝 Git History

```
d721e27 - Add Flask web interface with interactive mapping and exports
e52dfdf - Phase 4: BI dashboard generation complete
d4ebfa5 - Test analytical views: 6 SQL views created
364dc42 - Test SQLite migration: 75 tables, 13.8M records
39bb6be - Test reprojection: 75 shapefiles transformed to EPSG:2952
```

---

## 📄 License

MIT License - See [LICENSE](LICENSE)

---

## 🤝 Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines

---

## 👤 Author

**Liam** - GIS Pipeline Developer
[@yunglele98](https://github.com/yunglele98)

---

**Status:** Production Ready ✅ | **Last Updated:** 2026-02-28
