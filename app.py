import sqlite3
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from flask import Flask, render_template_string, request, jsonify, send_file
import folium
from folium.plugins import MarkerCluster
import json
import os
from datetime import datetime
import io
import geopandas as gpd
from shapely.wkt import loads
import zipfile

app = Flask(__name__)
DB_PATH = r"02_WORKING\04_SQL_DATABASE\KENSINGTON_PROD.sqlite"

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def get_summary_stats():
    conn = get_db_connection()
    try:
        building_count = pd.read_sql_query("SELECT COUNT(*) as count FROM v_building_density_summary", conn)['count'][0] if pd.read_sql_query("SELECT COUNT(*) as count FROM v_building_density_summary", conn)['count'][0] > 0 else 0
        road_count = pd.read_sql_query("SELECT COUNT(*) as count FROM v_road_network_stats", conn)['count'][0]
        landuse_count = pd.read_sql_query("SELECT COUNT(*) as count FROM v_land_use_summary", conn)['count'][0]

        # Get actual feature counts
        building_total = pd.read_sql_query("SELECT SUM(Count) as total FROM v_building_density_summary", conn)['total'][0] or 0
        landuse_total = pd.read_sql_query("SELECT SUM(Count) as total FROM v_land_use_summary", conn)['total'][0] or 0

        return {
            'building_count': int(building_total),
            'road_count': int(road_count),
            'landuse_count': int(landuse_total)
        }
    except Exception as e:
        print(f"Error getting stats: {e}")
        return {'building_count': 0, 'road_count': 0, 'landuse_count': 0}
    finally:
        conn.close()

def get_available_tables():
    conn = get_db_connection()
    try:
        tables = pd.read_sql_query(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name",
            conn
        )
        return tables['name'].tolist()
    finally:
        conn.close()

@app.route('/')
def dashboard():
    conn = get_db_connection()
    stats = get_summary_stats()

    # Fetch data for charts
    df_density = pd.read_sql_query(
        "SELECT Building_Class, Count FROM v_building_density_summary WHERE Building_Class IS NOT NULL ORDER BY Count DESC LIMIT 10",
        conn
    )
    df_roads = pd.read_sql_query(
        "SELECT Road_Class, Percent_of_Network FROM v_road_network_stats ORDER BY Percent_of_Network DESC LIMIT 10",
        conn
    )
    df_landuse = pd.read_sql_query(
        "SELECT Land_Use_Type, Count FROM v_land_use_summary ORDER BY Count DESC LIMIT 8",
        conn
    )
    conn.close()

    # Create interactive charts
    fig = make_subplots(
        rows=1, cols=3,
        subplot_titles=("Building Density", "Road Network", "Land Use"),
        specs=[[{"type": "bar"}, {"type": "pie"}, {"type": "bar"}]]
    )

    if not df_density.empty:
        fig.add_trace(
            go.Bar(y=df_density['Building_Class'], x=df_density['Count'], orientation='h',
                   marker=dict(color='#2ca02c'), name='Buildings',
                   hovertemplate='<b>%{y}</b><br>%{x:,}<extra></extra>'),
            row=1, col=1
        )

    if not df_roads.empty:
        fig.add_trace(
            go.Pie(labels=df_roads['Road_Class'], values=df_roads['Percent_of_Network'], name='Roads',
                   hovertemplate='<b>%{label}</b><br>%{value:.1f}%<extra></extra>'),
            row=1, col=2
        )

    if not df_landuse.empty:
        fig.add_trace(
            go.Bar(y=df_landuse['Land_Use_Type'], x=df_landuse['Count'], orientation='h',
                   marker=dict(color='#ff7f0e'), name='Land Use',
                   hovertemplate='<b>%{y}</b><br>%{x:,}<extra></extra>'),
            row=1, col=3
        )

    fig.update_layout(height=500, showlegend=False, hovermode='closest', template='plotly_white')
    chart_html = fig.to_html(include_plotlyjs='cdn', div_id="dashboard-charts")

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Kensington GIS Web Interface</title>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #f5f5f5; }}
            header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); }}
            header h1 {{ margin-bottom: 5px; }}
            header p {{ opacity: 0.9; }}
            nav {{ background: white; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
            nav ul {{ list-style: none; max-width: 1200px; margin: 0 auto; display: flex; gap: 0; }}
            nav a {{ display: block; padding: 15px 20px; color: #333; text-decoration: none; border-bottom: 3px solid transparent; transition: all 0.3s; }}
            nav a:hover {{ background: #f0f0f0; border-bottom-color: #667eea; }}
            nav a.active {{ color: #667eea; border-bottom-color: #667eea; }}
            .container {{ max-width: 1200px; margin: 20px auto; padding: 0 20px; }}
            .stats-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px; margin-bottom: 30px; }}
            .stat-card {{ background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); }}
            .stat-value {{ font-size: 2em; font-weight: bold; color: #667eea; }}
            .stat-label {{ color: #666; font-size: 0.9em; margin-top: 5px; }}
            .charts-container {{ background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); margin-bottom: 30px; }}
            .controls {{ background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); margin-bottom: 20px; display: flex; gap: 10px; }}
            select, input {{ padding: 8px 12px; border: 1px solid #ddd; border-radius: 4px; }}
            button {{ padding: 8px 16px; background: #667eea; color: white; border: none; border-radius: 4px; cursor: pointer; transition: 0.3s; }}
            button:hover {{ background: #764ba2; }}
            .data-table {{ background: white; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); overflow: hidden; }}
            table {{ width: 100%; border-collapse: collapse; }}
            th {{ background: #f0f0f0; padding: 12px; text-align: left; font-weight: 600; }}
            td {{ padding: 10px 12px; border-bottom: 1px solid #eee; }}
            tr:hover {{ background: #f9f9f9; }}
        </style>
    </head>
    <body>
        <header>
            <h1>🗺️ Kensington-Chinatown GIS Web Interface</h1>
            <p>Interactive Spatial Data Explorer | EPSG:2952 (NAD83 Ontario MTM Zone 10)</p>
        </header>

        <nav>
            <ul>
                <li><a href="/" class="active">Dashboard</a></li>
                <li><a href="/data">Data Browser</a></li>
                <li><a href="/map">Map View</a></li>
                <li><a href="/analytics">Analytics</a></li>
            </ul>
        </nav>

        <div class="container">
            <div class="stats-grid">
                <div class="stat-card">
                    <div class="stat-value">{stats.get('building_count', 0):,}</div>
                    <div class="stat-label">Buildings</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{stats.get('road_count', 0):,}</div>
                    <div class="stat-label">Road Segments</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{stats.get('landuse_count', 0):,}</div>
                    <div class="stat-label">Land Use Features</div>
                </div>
            </div>

            <div class="charts-container">
                {chart_html}
            </div>
        </div>
    </body>
    </html>
    """
    return html

@app.route('/data')
def data_browser():
    tables = get_available_tables()
    selected_table = request.args.get('table', tables[0] if tables else '')
    limit = request.args.get('limit', 100, type=int)

    conn = get_db_connection()
    try:
        if selected_table:
            df = pd.read_sql_query(f"SELECT * FROM [{selected_table}] LIMIT {limit}", conn)
            table_html = df.to_html(classes='data-table', border=0, index=False)
            row_count = pd.read_sql_query(f"SELECT COUNT(*) as count FROM [{selected_table}]", conn)['count'][0]
        else:
            table_html = "<p>No tables available</p>"
            row_count = 0
    finally:
        conn.close()

    table_options = ''.join([f'<option value="{t}"{"" if t != selected_table else " selected"}>{t}</option>' for t in tables])

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Data Browser - Kensington GIS</title>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #f5f5f5; }}
            header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); }}
            header h1 {{ margin-bottom: 5px; }}
            nav {{ background: white; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
            nav ul {{ list-style: none; max-width: 1200px; margin: 0 auto; display: flex; gap: 0; }}
            nav a {{ display: block; padding: 15px 20px; color: #333; text-decoration: none; border-bottom: 3px solid transparent; transition: all 0.3s; }}
            nav a.active {{ color: #667eea; border-bottom-color: #667eea; }}
            .container {{ max-width: 1200px; margin: 20px auto; padding: 0 20px; }}
            .controls {{ background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); margin-bottom: 20px; display: flex; gap: 10px; align-items: center; }}
            select, input {{ padding: 8px 12px; border: 1px solid #ddd; border-radius: 4px; }}
            button {{ padding: 8px 16px; background: #667eea; color: white; border: none; border-radius: 4px; cursor: pointer; }}
            button:hover {{ background: #764ba2; }}
            .data-table {{ background: white; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); overflow: auto; }}
            .data-table table {{ width: 100%; border-collapse: collapse; font-size: 0.9em; }}
            .data-table th {{ background: #f0f0f0; padding: 12px; text-align: left; font-weight: 600; position: sticky; top: 0; }}
            .data-table td {{ padding: 8px 12px; border-bottom: 1px solid #eee; }}
            .data-table tr:hover {{ background: #f9f9f9; }}
            .info {{ margin-top: 20px; padding: 10px; background: #e8f4f8; border-left: 4px solid #667eea; border-radius: 4px; }}
        </style>
    </head>
    <body>
        <header>
            <h1>📊 Data Browser</h1>
            <p>Browse and explore spatial tables from KENSINGTON_PROD.sqlite</p>
        </header>

        <nav>
            <ul>
                <li><a href="/">Dashboard</a></li>
                <li><a href="/data" class="active">Data Browser</a></li>
                <li><a href="/map">Map View</a></li>
                <li><a href="/analytics">Analytics</a></li>
            </ul>
        </nav>

        <div class="container">
            <div class="controls">
                <label for="table">Table:</label>
                <select id="table" onchange="location='/data?table=' + this.value + '&limit=' + document.getElementById('limit').value">
                    {table_options}
                </select>
                <label for="limit">Rows:</label>
                <input type="number" id="limit" value="{limit}" min="10" max="10000" onchange="location='/data?table={selected_table}&limit=' + this.value">
                <button onclick="window.location.href='/export/csv/{selected_table}?limit={limit}'">📥 CSV</button>
                <button onclick="window.location.href='/export/geojson/{selected_table}?limit={limit}'">📍 GeoJSON</button>
                <button onclick="window.location.href='/export/shapefile/{selected_table}?limit={limit}'">📦 Shapefile</button>
            </div>

            <div class="data-table">
                {table_html}
            </div>

            <div class="info">
                <strong>{selected_table}</strong> | Total rows: {row_count:,} | Showing: {min(limit, row_count):,}
            </div>
        </div>
    </body>
    </html>
    """
    return html

@app.route('/map')
def map_view():
    # Get list of spatial tables
    conn = get_db_connection()
    try:
        spatial_tables = pd.read_sql_query(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'v_%' ORDER BY name LIMIT 20",
            conn
        )
        table_list = spatial_tables['name'].tolist()
    finally:
        conn.close()

    # Create table options for dropdown
    table_options = ''.join([f'<option value="{t}">{t}</option>' for t in table_list[:10]])

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Map View - Kensington GIS</title>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">
        <script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #f5f5f5; }}
            header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); }}
            header h1 {{ margin-bottom: 5px; }}
            nav {{ background: white; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
            nav ul {{ list-style: none; display: flex; gap: 0; }}
            nav a {{ display: block; padding: 15px 20px; color: #333; text-decoration: none; border-bottom: 3px solid transparent; }}
            nav a.active {{ color: #667eea; border-bottom-color: #667eea; }}
            .map-container {{ display: flex; height: calc(100vh - 130px); }}
            #map {{ flex: 1; }}
            .sidebar {{ width: 280px; background: white; box-shadow: -2px 0 8px rgba(0,0,0,0.1); overflow-y: auto; padding: 15px; }}
            .sidebar h3 {{ color: #667eea; margin-bottom: 10px; margin-top: 15px; font-size: 0.9em; }}
            .sidebar h3:first-child {{ margin-top: 0; }}
            select {{ width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px; margin-bottom: 10px; font-size: 0.85em; }}
            button {{ width: 100%; padding: 10px; background: #667eea; color: white; border: none; border-radius: 4px; cursor: pointer; margin-bottom: 10px; font-size: 0.9em; }}
            button:hover {{ background: #764ba2; }}
            .layer-item {{ display: flex; align-items: center; gap: 8px; margin-bottom: 8px; font-size: 0.9em; }}
            .layer-item input[type="checkbox"] {{ cursor: pointer; }}
            .feature-count {{ background: #f0f0f0; padding: 8px; border-radius: 4px; font-size: 0.85em; color: #666; margin-bottom: 10px; }}
            .color-legend {{ font-size: 0.85em; }}
            .color-box {{ display: inline-block; width: 16px; height: 16px; margin-right: 5px; border-radius: 2px; vertical-align: middle; }}
        </style>
    </head>
    <body>
        <header>
            <h1>🗺️ Interactive Map View</h1>
            <p>Explore spatial data with layer controls | EPSG:2952</p>
        </header>

        <nav>
            <ul>
                <li><a href="/">Dashboard</a></li>
                <li><a href="/data">Data Browser</a></li>
                <li><a href="/map" class="active">Map View</a></li>
                <li><a href="/analytics">Analytics</a></li>
            </ul>
        </nav>

        <div class="map-container">
            <div id="map"></div>
            <div class="sidebar">
                <h3>Load Layers</h3>
                <select id="tableSelect">
                    <option value="">Select a table...</option>
                    {table_options}
                </select>
                <button onclick="loadLayer()">Load Layer (500 rows)</button>

                <h3>Active Layers</h3>
                <div id="layerList"></div>

                <h3>Legend</h3>
                <div class="color-legend">
                    <div class="layer-item">
                        <span class="color-box" style="background: #0066cc;"></span>
                        Points
                    </div>
                    <div class="layer-item">
                        <span class="color-box" style="background: #ff6600;"></span>
                        LineStrings
                    </div>
                    <div class="layer-item">
                        <span class="color-box" style="background: #00cc66;"></span>
                        Polygons
                    </div>
                </div>

                <h3>Map Info</h3>
                <div style="font-size: 0.85em; color: #666;">
                    <strong>Kensington-Chinatown</strong><br>
                    CRS: EPSG:2952<br>
                    Ontario MTM Zone 10<br><br>
                    <em>Click on features for details.</em>
                </div>
            </div>
        </div>

        <script>
            var map = L.map('map').setView([43.655, -79.402], 14);
            L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
                attribution: '&copy; OpenStreetMap contributors',
                maxZoom: 19
            }}).addTo(map);

            var activeLayers = {{}};
            var layerControl = L.control.layers({{}}, {{}}).addTo(map);

            function getStyleForGeometry(geomType) {{
                switch(geomType) {{
                    case 'Point':
                        return {{ radius: 5, fillColor: '#0066cc', color: '#0066cc', weight: 2, opacity: 1, fillOpacity: 0.8 }};
                    case 'LineString':
                    case 'MultiLineString':
                        return {{ color: '#ff6600', weight: 3, opacity: 0.8 }};
                    case 'Polygon':
                    case 'MultiPolygon':
                        return {{ color: '#00cc66', weight: 2, opacity: 0.8, fillColor: '#00cc66', fillOpacity: 0.2 }};
                    default:
                        return {{ color: '#333', weight: 1, opacity: 0.8 }};
                }}
            }}

            function loadLayer() {{
                var table = document.getElementById('tableSelect').value;
                if (!table) {{
                    alert('Please select a table');
                    return;
                }}

                fetch('/export/geojson/' + table + '?limit=500')
                    .then(response => response.json())
                    .then(geojson => {{
                        if (activeLayers[table]) {{
                            map.removeLayer(activeLayers[table]);
                        }}

                        var layer = L.geoJSON(geojson, {{
                            onEachFeature: function(feature, layer) {{
                                var props = feature.properties;
                                var html = '<div style="font-size: 0.85em; max-height: 200px; overflow-y: auto;"><strong>' + table + '</strong><br>';
                                for (var key in props) {{
                                    if (key !== 'geometry') {{
                                        var value = props[key];
                                        if (value && typeof value === 'string' && value.length > 50) {{
                                            value = value.substring(0, 50) + '...';
                                        }}
                                        html += '<strong>' + key + ':</strong> ' + (value || 'N/A') + '<br>';
                                    }}
                                }}
                                html += '</div>';
                                layer.bindPopup(html);
                            }},
                            pointToLayer: function(feature, latlng) {{
                                return L.circleMarker(latlng, getStyleForGeometry('Point'));
                            }},
                            style: function(feature) {{
                                var geomType = feature.geometry ? feature.geometry.type : null;
                                return getStyleForGeometry(geomType);
                            }}
                        }});

                        layer.addTo(map);
                        activeLayers[table] = layer;

                        // Update layer list
                        updateLayerList();

                        // Zoom to layer bounds
                        var bounds = layer.getBounds();
                        if (bounds.isValid()) {{
                            map.fitBounds(bounds, {{ padding: [50, 50] }});
                        }}

                        // Add to layer control
                        layerControl.addOverlay(layer, table);
                    }})
                    .catch(error => alert('Error loading layer: ' + error.message));
            }}

            function updateLayerList() {{
                var html = '';
                for (var table in activeLayers) {{
                    var count = activeLayers[table].getLayers().length;
                    html += '<div class="layer-item">' +
                            '<input type="checkbox" checked onchange="toggleLayer(\'' + table + '\', this.checked)">' +
                            '<span>' + table + ' (' + count + ')</span>' +
                            '<button onclick="removeLayer(\'' + table + '\');" style="width: auto; padding: 4px 8px; margin: 0; font-size: 0.75em;">✕</button>' +
                            '</div>';
                }}
                document.getElementById('layerList').innerHTML = html || '<p style="color: #999; font-size: 0.85em;">No layers loaded</p>';
            }}

            function toggleLayer(table, visible) {{
                if (visible) {{
                    map.addLayer(activeLayers[table]);
                }} else {{
                    map.removeLayer(activeLayers[table]);
                }}
            }}

            function removeLayer(table) {{
                map.removeLayer(activeLayers[table]);
                layerControl.removeLayer(activeLayers[table]);
                delete activeLayers[table];
                updateLayerList();
            }}

            updateLayerList();
        </script>
    </body>
    </html>
    """
    return html

@app.route('/analytics')
def analytics():
    conn = get_db_connection()

    # Fetch analytical view data
    try:
        df_density = pd.read_sql_query(
            "SELECT Building_Class, Count FROM v_building_density_summary ORDER BY Count DESC LIMIT 15",
            conn
        )
        df_roads = pd.read_sql_query(
            "SELECT Road_Class, Percent_of_Network FROM v_road_network_stats ORDER BY Percent_of_Network DESC",
            conn
        )
    finally:
        conn.close()

    # Create detailed charts
    fig = make_subplots(
        rows=2, cols=1,
        subplot_titles=("Building Density Analysis", "Road Network Distribution"),
        vertical_spacing=0.12,
        specs=[[{"type": "bar"}], [{"type": "pie"}]]
    )

    if not df_density.empty:
        fig.add_trace(
            go.Bar(y=df_density['Building_Class'], x=df_density['Count'], orientation='h',
                   marker=dict(color='#2ca02c'),
                   hovertemplate='<b>%{y}</b><br>Buildings: %{x:,}<extra></extra>'),
            row=1, col=1
        )

    if not df_roads.empty:
        fig.add_trace(
            go.Pie(labels=df_roads['Road_Class'], values=df_roads['Percent_of_Network'],
                   hovertemplate='<b>%{label}</b><br>%{value:.2f}%<extra></extra>'),
            row=2, col=1
        )

    fig.update_layout(height=800, showlegend=False, template='plotly_white')
    chart_html = fig.to_html(include_plotlyjs='cdn', div_id="analytics-charts")

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Analytics - Kensington GIS</title>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #f5f5f5; }}
            header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 20px; }}
            header h1 {{ margin-bottom: 5px; }}
            nav {{ background: white; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
            nav ul {{ list-style: none; display: flex; gap: 0; }}
            nav a {{ display: block; padding: 15px 20px; color: #333; text-decoration: none; border-bottom: 3px solid transparent; }}
            nav a.active {{ color: #667eea; border-bottom-color: #667eea; }}
            .container {{ max-width: 1200px; margin: 20px auto; padding: 0 20px; }}
            .charts-container {{ background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); }}
        </style>
    </head>
    <body>
        <header>
            <h1>📈 Analytics</h1>
            <p>Detailed analysis of spatial data patterns</p>
        </header>

        <nav>
            <ul>
                <li><a href="/">Dashboard</a></li>
                <li><a href="/data">Data Browser</a></li>
                <li><a href="/map">Map View</a></li>
                <li><a href="/analytics" class="active">Analytics</a></li>
            </ul>
        </nav>

        <div class="container">
            <div class="charts-container">
                {chart_html}
            </div>
        </div>
    </body>
    </html>
    """
    return html

@app.route('/api/tables')
def api_tables():
    return jsonify(get_available_tables())

@app.route('/api/table/<table_name>')
def api_table(table_name):
    limit = request.args.get('limit', 100, type=int)
    offset = request.args.get('offset', 0, type=int)

    conn = get_db_connection()
    try:
        df = pd.read_sql_query(f"SELECT * FROM [{table_name}] LIMIT {limit} OFFSET {offset}", conn)
        return jsonify(df.to_dict(orient='records'))
    finally:
        conn.close()

@app.route('/export/csv/<table_name>')
def export_csv(table_name):
    limit = request.args.get('limit', 10000, type=int)
    conn = get_db_connection()
    try:
        df = pd.read_sql_query(f"SELECT * FROM [{table_name}] LIMIT {limit}", conn)
        output = io.StringIO()
        df.to_csv(output, index=False)
        output.seek(0)

        return send_file(
            io.BytesIO(output.getvalue().encode()),
            mimetype='text/csv',
            as_attachment=True,
            download_name=f"{table_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 400
    finally:
        conn.close()

@app.route('/export/geojson/<table_name>')
def export_geojson(table_name):
    limit = request.args.get('limit', 10000, type=int)
    conn = get_db_connection()
    try:
        # Try to find geometry column
        df = pd.read_sql_query(f"SELECT * FROM [{table_name}] LIMIT 1", conn)
        geom_col = None
        for col in df.columns:
            if col.lower() in ['geometry', 'geom', 'wkt', 'shape']:
                geom_col = col
                break

        if not geom_col:
            return jsonify({'error': 'No geometry column found in table'}), 400

        # Read full data
        df = pd.read_sql_query(f"SELECT * FROM [{table_name}] LIMIT {limit}", conn)

        # Convert WKT to geometry
        try:
            df['geometry'] = df[geom_col].apply(lambda x: loads(x) if isinstance(x, str) else None)
            gdf = gpd.GeoDataFrame(df, geometry='geometry', crs='EPSG:2952')

            # Remove the original WKT column
            if geom_col != 'geometry':
                gdf = gdf.drop(columns=[geom_col])

            geojson_str = gdf.to_json()

            return send_file(
                io.BytesIO(geojson_str.encode()),
                mimetype='application/json',
                as_attachment=True,
                download_name=f"{table_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.geojson"
            )
        except Exception as e:
            return jsonify({'error': f'Failed to convert geometry: {str(e)}'}), 400
    except Exception as e:
        return jsonify({'error': str(e)}), 400
    finally:
        conn.close()

@app.route('/export/shapefile/<table_name>')
def export_shapefile(table_name):
    limit = request.args.get('limit', 10000, type=int)
    conn = get_db_connection()
    try:
        # Try to find geometry column
        df = pd.read_sql_query(f"SELECT * FROM [{table_name}] LIMIT 1", conn)
        geom_col = None
        for col in df.columns:
            if col.lower() in ['geometry', 'geom', 'wkt', 'shape']:
                geom_col = col
                break

        if not geom_col:
            return jsonify({'error': 'No geometry column found in table'}), 400

        # Read full data
        df = pd.read_sql_query(f"SELECT * FROM [{table_name}] LIMIT {limit}", conn)

        # Convert WKT to geometry
        df['geometry'] = df[geom_col].apply(lambda x: loads(x) if isinstance(x, str) else None)
        gdf = gpd.GeoDataFrame(df, geometry='geometry', crs='EPSG:2952')

        if geom_col != 'geometry':
            gdf = gdf.drop(columns=[geom_col])

        # Create temporary directory and write shapefile
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            shp_path = os.path.join(tmpdir, table_name)
            gdf.to_file(shp_path, driver='ESRI Shapefile')

            # Create zip archive
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
                for file in os.listdir(tmpdir):
                    file_path = os.path.join(tmpdir, file)
                    arcname = os.path.join(table_name, file)
                    zf.write(file_path, arcname)

            zip_buffer.seek(0)
            return send_file(
                zip_buffer,
                mimetype='application/zip',
                as_attachment=True,
                download_name=f"{table_name}_shapefile_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
            )
    except Exception as e:
        return jsonify({'error': str(e)}), 400
    finally:
        conn.close()

if __name__ == '__main__':
    print(f"Starting Kensington GIS Web Interface...")
    print(f"Database: {DB_PATH}")
    print(f"Open your browser and navigate to: http://localhost:5000")
    app.run(debug=True, host='localhost', port=5000)
