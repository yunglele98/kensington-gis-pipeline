# Database Documentation

## Overview

KENSINGTON_PROD.sqlite is the central database for the Kensington-Chinatown GIS pipeline.

**Location:** `02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite`
**Size:** 11.57 GB
**Format:** SQLite 3
**CRS:** EPSG:2952 (NAD83 Ontario MTM Zone 10)
**Geometry:** WKT (Well-Known Text)

---

## Database Statistics

| Metric | Value |
|--------|-------|
| **Spatial Tables** | 75 |
| **Analytical Views** | 6 |
| **Total Records** | 13.8M+ |
| **CRS** | EPSG:2952 |
| **Geometry Format** | WKT |
| **Database Size** | 11.57 GB |

---

## Spatial Tables

### Overview

All 75 tables are spatial, containing geometry as WKT text in a geometry column.

### Common Columns

- **id** — Unique identifier
- **geometry** — WKT geometry (Point, LineString, Polygon)
- Various attribute columns depending on data source

### Example Tables

**Building Data:**
- `building_mtm10` — 3.06M building features
- `3dmassingshapefile_2025_wgs84_mtm10` — 3D building models
- `gis_osm_buildings_a_free_1_mtm10` — OpenStreetMap buildings

**Road Network:**
- `cycling_network___4326_mtm10` — Bike routes
- Multiple road/street data tables

**Land Use:**
- `gis_osm_landuse_a_free_1_mtm10` — Land use zones
- `amenity_mtm10` — Points of interest

**Administrative:**
- `aires_de_diffusion_kensington_chinatown_mtm10` — Dissemination areas
- Census and demographic data

### Table Schema Example

```sql
CREATE TABLE building_mtm10 (
    id INTEGER PRIMARY KEY,
    @id TEXT,
    access TEXT,
    addr_city TEXT,
    addr_house TEXT,
    -- ... 40+ attribute columns ...
    geometry TEXT  -- WKT geometry
);
```

---

## Analytical Views

### 1. v_building_density_summary

**Purpose:** Count buildings by feature class

```sql
SELECT 
    Building_Class,
    COUNT(*) as Count
FROM building_mtm10
GROUP BY Building_Class
ORDER BY Count DESC;
```

**Columns:**
- `Building_Class` — Building type/class
- `Count` — Number of buildings

**Records:** ~20 classes

### 2. v_road_network_stats

**Purpose:** Road types and network composition

```sql
SELECT 
    Road_Class,
    CAST(Percent_of_Network AS REAL) as Percent_of_Network
FROM road_data
ORDER BY Percent_of_Network DESC;
```

**Columns:**
- `Road_Class` — Road type (primary, secondary, residential, etc.)
- `Percent_of_Network` — Percentage of total network

**Records:** ~10 road types

### 3. v_land_use_summary

**Purpose:** Land use distribution

```sql
SELECT 
    Land_Use_Type,
    COUNT(*) as Count
FROM land_use_data
GROUP BY Land_Use_Type
ORDER BY Count DESC;
```

**Columns:**
- `Land_Use_Type` — Category (residential, commercial, park, etc.)
- `Count` — Number of features

**Records:** ~8 categories

### 4. v_poi_distribution

**Purpose:** Points of interest by type

### 5. v_bicycle_parking_by_street

**Purpose:** Bike parking locations

### 6. v_permit_status_summary

**Purpose:** Building permit statistics

---

## Querying the Database

### Using SQLite CLI

```bash
# Open database
sqlite3 02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite

# List tables
.tables

# View table schema
.schema building_mtm10

# Run query
SELECT COUNT(*) FROM building_mtm10;
```

### Using Python with Pandas

```python
import sqlite3
import pandas as pd

db_path = "02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite"
conn = sqlite3.connect(db_path)

# Query example
df = pd.read_sql_query("SELECT * FROM building_mtm10 LIMIT 100", conn)
print(df.head())

conn.close()
```

### Using GeoPandas

```python
import geopandas as gpd
from shapely.wkt import loads

db_path = "02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite"
conn = sqlite3.connect(db_path)

df = pd.read_sql_query("SELECT * FROM building_mtm10 LIMIT 1000", conn)
df['geometry'] = df['geometry'].apply(loads)
gdf = gpd.GeoDataFrame(df, geometry='geometry', crs='EPSG:2952')

conn.close()
```

---

## Geometry Format

### WKT Examples

**Point:**
```
POINT (500000 4500000)
```

**LineString:**
```
LINESTRING (500000 4500000, 500100 4500100, 500200 4500200)
```

**Polygon:**
```
POLYGON ((500000 4500000, 500100 4500000, 500100 4500100, 500000 4500100, 500000 4500000))
```

### Converting WKT to GeoJSON

```python
from shapely.wkt import loads
import geopandas as gpd

# Parse WKT
wkt_str = "POINT (500000 4500000)"
geometry = loads(wkt_str)

# Convert to GeoDataFrame
gdf = gpd.GeoDataFrame(
    [{'geometry': geometry}],
    crs='EPSG:2952'
)

# Export as GeoJSON
geojson = gdf.to_json()
```

---

## CRS: EPSG:2952

**Name:** NAD83 / Ontario MTM Zone 10

**Details:**
- **Authority:** EPSG
- **Code:** 2952
- **Type:** Projected (Meters)
- **Datum:** NAD83
- **Zone:** Ontario MTM Zone 10
- **Units:** Meters
- **Area:** Ontario, Canada

**Bounds (approximate):**
- North: 4,900,000 m
- South: 4,200,000 m
- East: 900,000 m
- West: 200,000 m

---

## Performance

### Query Performance

**View queries:** <100ms (sub-second)
```sql
SELECT * FROM v_building_density_summary;  -- ~50ms
SELECT * FROM v_road_network_stats;        -- ~30ms
SELECT * FROM v_land_use_summary;          -- ~40ms
```

**Large table queries:**
```sql
SELECT COUNT(*) FROM building_mtm10;  -- ~2 seconds
SELECT * FROM building_mtm10 LIMIT 1000;  -- ~3 seconds
```

### Optimization Tips

1. **Use views** for pre-aggregated data
2. **Add LIMIT** when exploring large tables
3. **Create indexes** on frequently queried columns
4. **Use spatial indexes** for geometry operations

---

## Backup & Maintenance

### Backup Database

```bash
# Create backup
cp 02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite backup.sqlite
```

### Check Database Integrity

```bash
sqlite3 02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite "PRAGMA integrity_check;"
```

### Vacuum Database (Optimize)

```bash
sqlite3 02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite "VACUUM;"
```

---

## Data Dictionary

### Column Naming Conventions

- `id` — Primary key
- `@id` — External identifier
- `addr_*` — Address components
- `geometry` — Spatial geometry
- `*_type` or `*_class` — Categories

### Common Attributes

| Column | Description |
|--------|-------------|
| id | Unique identifier |
| @id | External/source ID |
| geometry | WKT geometry |
| Building_Class | Building type |
| Road_Class | Road type |
| Land_Use_Type | Land use category |
| Count | Feature count |

---

## Troubleshooting

### Issue: Database file too large

**Solution:** Database is 11.57 GB by design
- Contains 13.8M features
- Use views for faster queries
- Export subsets to smaller files

### Issue: Slow queries

**Solution:**
- Use LIMIT clause: `LIMIT 1000`
- Query views instead of raw tables
- Use export functions with limits

### Issue: Geometry parsing errors

**Solution:**
```python
from shapely.wkt import loads

try:
    geom = loads(wkt_string)
except Exception as e:
    print(f"Invalid WKT: {e}")
```

---

**Last Updated:** 2026-02-28
