# Setup & Installation Guide

## System Requirements

- **OS:** Windows 10/11, macOS, or Linux
- **Python:** 3.10 or higher
- **RAM:** 8 GB minimum (16 GB recommended for full dataset)
- **Disk Space:** 15+ GB (11.57 GB for database + 12 GB for shapefiles)
- **Git:** Latest version

---

## Step 1: Install Python

### Windows
1. Download [Miniforge3](https://github.com/conda-forge/miniforge)
2. Run installer and follow prompts
3. Select "Add to PATH"
4. Verify installation:
   ```bash
   python --version
   ```

### macOS
```bash
brew install miniforge
conda init zsh
```

### Linux
```bash
wget https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
bash Miniforge3-Linux-x86_64.sh
```

---

## Step 2: Clone Repository

```bash
git clone https://github.com/yunglele98/kensington-gis-pipeline.git
cd kensington-gis-pipeline
```

---

## Step 3: Create Virtual Environment

```bash
# Create environment
python -m venv venv

# Activate (Windows)
venv\Scripts\activate

# Activate (macOS/Linux)
source venv/bin/activate
```

---

## Step 4: Install Dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

**What's installed:**
- Flask 3.0+ (web framework)
- Pandas 2.0+ (data processing)
- Plotly 5.0+ (interactive charts)
- GeoPandas 0.12+ (spatial operations)
- Shapely 2.0+ (geometry)
- Folium 0.14+ (mapping)

---

## Step 5: Verify Database

```bash
# Check database exists
ls -la 02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite

# Query database
sqlite3 02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite ".tables"
```

Expected output: 75+ table names

---

## Step 6: Start Web App

```bash
python app.py
```

**Expected output:**
```
 * Serving Flask app 'app'
 * Debug mode: on
 * Running on http://localhost:5000
```

---

## Step 7: Open in Browser

Visit: **http://localhost:5000**

---

## Quick Start Commands

```bash
# Clone and setup (all-in-one)
git clone https://github.com/yunglele98/kensington-gis-pipeline.git
cd kensington-gis-pipeline
python -m venv venv
source venv/bin/activate  # or venv\Scripts\activate (Windows)
pip install -r requirements.txt
python app.py

# Then visit http://localhost:5000
```

---

## Common Issues

### Issue: ModuleNotFoundError: No module named 'flask'

**Solution:**
```bash
pip install -r requirements.txt
```

### Issue: Database file not found

**Solution:**
1. Verify you're in the correct directory: `pwd`
2. Check file exists: `ls 02_WORKING/04_SQL_DATABASE/`
3. If missing, restore from backup or contact maintainer

### Issue: Port 5000 already in use

**Solution:**
```bash
# Option 1: Use different port
# Edit app.py, change: app.run(port=5001)

# Option 2: Kill process on port 5000
lsof -ti:5000 | xargs kill -9  # macOS/Linux
netstat -ano | findstr :5000   # Windows
```

### Issue: Permission denied (macOS/Linux)

**Solution:**
```bash
chmod +x app.py
python app.py
```

---

## Project Structure After Setup

```
kensington-gis-pipeline/
├── app.py
├── generate_dashboard.py
├── requirements.txt
├── README.md
├── CONTRIBUTING.md
├── LICENSE
├── .gitignore
├── docs/
│   ├── SETUP.md (this file)
│   ├── WEB_APP.md
│   ├── DATABASE.md
│   └── PIPELINE.md
├── tests/
├── 02_WORKING/
│   ├── 01_MTM10_STAGED_SHP/  ← 12 GB shapefiles
│   ├── 04_SQL_DATABASE/
│   │   └── KENSINGTON_PROD.sqlite  ← 11.57 GB database
│   └── 05_ANALYSIS_OUTPUTS/
│       └── Kensington_Report.html
└── venv/ (created by setup)
```

---

## Database Details

**Location:** `02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite`

**Size:** 11.57 GB

**Tables:** 75 spatial tables with WKT geometry

**Views:** 6 analytical views

**CRS:** EPSG:2952 (NAD83 Ontario MTM Zone 10)

### Access Database Directly

```bash
# Install SQLite (if needed)
brew install sqlite3  # macOS
sudo apt install sqlite3  # Ubuntu

# Open database
sqlite3 02_WORKING/04_SQL_DATABASE/KENSINGTON_PROD.sqlite

# View tables
.tables

# Query example
SELECT COUNT(*) FROM building_mtm10;

# Exit
.quit
```

---

## Generating Dashboard

```bash
python generate_dashboard.py
```

**Output:** `02_WORKING/05_ANALYSIS_OUTPUTS/Kensington_Report.html`

---

## Next Steps

1. **Explore the web app** at http://localhost:5000
2. **Load data** from the Data Browser
3. **View maps** in the Map View
4. **Export data** in CSV/GeoJSON/Shapefile format
5. **Review docs** in the `docs/` folder

---

## Support

- **Issues:** https://github.com/yunglele98/kensington-gis-pipeline/issues
- **Documentation:** See `docs/` folder
- **Contributing:** See [CONTRIBUTING.md](../CONTRIBUTING.md)

---

**Enjoy exploring the Kensington-Chinatown GIS data!** 🗺️
