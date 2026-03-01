# Web Application Documentation

## Overview

The Kensington GIS Web Application is a Flask-based web interface for exploring, analyzing, and exporting spatial data from the KENSINGTON_PROD.sqlite database.

**Running:** `python app.py`
**URL:** http://localhost:5000
**Database:** KENSINGTON_PROD.sqlite (EPSG:2952)

---

## Pages

### 1. Dashboard (/)

Interactive visualization of spatial data analysis.

**Features:**
- Summary statistics (buildings, roads, land use counts)
- 3 interactive Plotly charts:
  - Building Density by Class (horizontal bar)
  - Road Network Distribution (pie chart)
  - Land Use Distribution (horizontal bar)
- Responsive grid layout
- Real-time data from analytical views

**Data Sources:**
- v_building_density_summary
- v_road_network_stats
- v_land_use_summary

### 2. Data Browser (/data)

Browse and export spatial tables.

**Features:**
- Table selector dropdown (75+ tables)
- Dynamic row limiting (10-10000 rows)
- Interactive HTML table with hover effects
- Feature count display
- 3 export buttons:
  - 📥 CSV Export
  - 📍 GeoJSON Export
  - 📦 Shapefile Export

**Query Parameters:**
- `table` — Table to display (default: first table)
- `limit` — Rows per page (default: 100, max: 10000)

**Example:**
```
/data?table=building_mtm10&limit=500
```

### 3. Map View (/map)

Interactive geospatial mapping with layer controls.

**Features:**
- Leaflet.js base map (OpenStreetMap tiles)
- Dynamic layer loading from spatial tables
- Layer management sidebar:
  - Table selector
  - Load button (max 500 features)
  - Active layers list with checkboxes
  - Color legend
- Feature popups with full attribute data
- Geometry-aware styling:
  - Points: Blue circles (5px)
  - LineStrings: Orange lines (3px)
  - Polygons: Green outline with 20% fill
- Auto-zoom to layer bounds
- Toggle/remove layers

**JavaScript API:**
```javascript
loadLayer()           // Load selected table
toggleLayer(table)    // Show/hide layer
removeLayer(table)    // Remove layer
updateLayerList()     // Refresh sidebar
```

**Notes:**
- Limited to 500 features per layer
- WKT geometry automatically converted to GeoJSON
- CRS preserved (EPSG:2952)

### 4. Analytics (/analytics)

Detailed analysis charts.

**Features:**
- Building Density Analysis (bar chart, 15 classes)
- Road Network Distribution (pie chart)
- Full dataset analysis (not limited to summary)

**Data Sources:**
- v_building_density_summary
- v_road_network_stats

---

## API Endpoints

### Data Retrieval

**List all tables:**
```
GET /api/tables
Returns: ["table1", "table2", ...]
```

**Get table data (JSON):**
```
GET /api/table/<table_name>?limit=100&offset=0
Returns: JSON array of records
```

### Data Export

**CSV Export:**
```
GET /export/csv/<table_name>?limit=5000
Returns: CSV file download
```

**GeoJSON Export:**
```
GET /export/geojson/<table_name>?limit=1000
Returns: GeoJSON file download
```

**Shapefile Export:**
```
GET /export/shapefile/<table_name>?limit=500
Returns: Zipped ESRI Shapefile
```

**Query Parameters:**
- `limit` — Maximum rows (1-10000, default varies by format)

---

## Architecture

```
app.py
├── Flask app initialization
├── Database connection pool
├── Helper functions:
│   ├── get_db_connection()
│   ├── get_summary_stats()
│   ├── get_available_tables()
│
├── Route handlers:
│   ├── @app.route('/') → dashboard()
│   ├── @app.route('/data') → data_browser()
│   ├── @app.route('/map') → map_view()
│   ├── @app.route('/analytics') → analytics()
│   ├── @app.route('/api/tables') → api_tables()
│   ├── @app.route('/api/table/<table>') → api_table()
│   ├── @app.route('/export/csv/<table>') → export_csv()
│   ├── @app.route('/export/geojson/<table>') → export_geojson()
│   └── @app.route('/export/shapefile/<table>') → export_shapefile()
│
└── Main entry point
    └── app.run(debug=True, host='localhost', port=5000)
```

---

## Styling & UI

**Color Scheme:**
- Primary: #667eea (blue-purple)
- Secondary: #764ba2 (deep purple)
- Background: #f5f5f5 (light gray)
- Cards: white with subtle shadows

**Responsive Design:**
- Mobile-friendly flexbox layout
- Sidebar collapses on smaller screens
- Map view adapts to container
- Charts responsive via Plotly

---

## Performance

**Optimization techniques:**
- Database connection pooling
- Limited feature sets (500 max per layer)
- CDN-based JavaScript (Plotly, Leaflet)
- Lightweight CSS/HTML
- Server-side geometry conversion

**Typical response times:**
- Dashboard load: <1 second
- Data browser: <500ms per page
- Map layer load: 1-3 seconds (500 features)
- Export generation: 1-5 seconds depending on size

---

## Dependencies

```
flask>=3.0.0          # Web framework
pandas>=2.0.0         # Data processing
plotly>=5.0.0         # Interactive charts
geopandas>=0.12.0     # Spatial data
shapely>=2.0.0        # Geometry operations
folium>=0.14.0        # Map visualization
```

---

## Troubleshooting

**Issue: Port 5000 already in use**
```bash
# Change port in app.py:
app.run(debug=True, host='localhost', port=5001)
```

**Issue: Database not found**
```bash
# Ensure database path is correct:
DB_PATH = r"02_WORKING\04_SQL_DATABASE\KENSINGTON_PROD.sqlite"
```

**Issue: Geometry export fails**
- Check table has WKT geometry column
- Named as: geometry, geom, wkt, or shape
- Data is valid WKT format

**Issue: Map features not appearing**
- Check layer loaded with checkboxes enabled
- Verify feature count in sidebar
- Check browser console for errors

---

## Future Enhancements

- [ ] REST API with FastAPI
- [ ] Real-time data updates via WebSockets
- [ ] Advanced spatial analysis tools
- [ ] Heat maps and density visualization
- [ ] User authentication & roles
- [ ] Database query builder UI
- [ ] PDF report generation
- [ ] Custom layer styling UI
- [ ] Vector tiles for large datasets
- [ ] Caching layer for performance

---

**Last Updated:** 2026-02-28
