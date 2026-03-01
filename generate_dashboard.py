import sqlite3
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import os
from datetime import datetime

# Configuration
DB_PATH = r"02_WORKING\04_SQL_DATABASE\KENSINGTON_PROD.sqlite"
OUTPUT_HTML = r"02_WORKING\05_ANALYSIS_OUTPUTS\Kensington_Report.html"

def generate_report():
    print(f"Generating Interactive Business Intelligence Report: {OUTPUT_HTML}...")
    os.makedirs(os.path.dirname(OUTPUT_HTML), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)

    # --- Fetch Data ---
    try:
        df_density = pd.read_sql_query(
            "SELECT Building_Class, Count FROM v_building_density_summary WHERE Building_Class IS NOT NULL ORDER BY Count DESC",
            conn
        )
        print("  [OK] Building Density data fetched")
    except Exception as e:
        print(f"  [WARN] Could not fetch density data: {e}")
        df_density = pd.DataFrame()

    try:
        df_roads = pd.read_sql_query(
            "SELECT Road_Class, Percent_of_Network FROM v_road_network_stats ORDER BY Percent_of_Network DESC LIMIT 10",
            conn
        )
        print("  [OK] Road Network data fetched")
    except Exception as e:
        print(f"  [WARN] Could not fetch road data: {e}")
        df_roads = pd.DataFrame()

    try:
        df_landuse = pd.read_sql_query(
            "SELECT Land_Use_Type, Count FROM v_land_use_summary ORDER BY Count DESC LIMIT 8",
            conn
        )
        print("  [OK] Land Use data fetched")
    except Exception as e:
        print(f"  [WARN] Could not fetch land use data: {e}")
        df_landuse = pd.DataFrame()

    # --- Summary Statistics ---
    try:
        stats = conn.execute(
            "SELECT (SELECT COUNT(*) FROM buildings) as building_count, (SELECT COUNT(*) FROM roads) as road_count, (SELECT COUNT(*) FROM land_use) as landuse_count"
        ).fetchone()
        building_count, road_count, landuse_count = stats if stats else (0, 0, 0)
    except:
        building_count, road_count, landuse_count = 0, 0, 0

    conn.close()

    # --- Create Interactive Charts ---
    fig = make_subplots(
        rows=3, cols=1,
        subplot_titles=("Building Density by Class", "Road Network Distribution", "Land Use Categories"),
        vertical_spacing=0.12,
        specs=[[{"type": "bar"}], [{"type": "pie"}], [{"type": "bar"}]]
    )

    # Chart 1: Building Density (Bar)
    if not df_density.empty:
        fig.add_trace(
            go.Bar(
                y=df_density['Building_Class'],
                x=df_density['Count'],
                orientation='h',
                marker=dict(color='#2ca02c'),
                name='Building Count',
                hovertemplate='<b>%{y}</b><br>Count: %{x:,}<extra></extra>'
            ),
            row=1, col=1
        )

    # Chart 2: Road Network (Pie)
    if not df_roads.empty:
        fig.add_trace(
            go.Pie(
                labels=df_roads['Road_Class'],
                values=df_roads['Percent_of_Network'],
                name='Road Network',
                hovertemplate='<b>%{label}</b><br>%{value:.1f}%<extra></extra>'
            ),
            row=2, col=1
        )

    # Chart 3: Land Use (Bar)
    if not df_landuse.empty:
        fig.add_trace(
            go.Bar(
                y=df_landuse['Land_Use_Type'],
                x=df_landuse['Count'],
                orientation='h',
                marker=dict(color='#ff7f0e'),
                name='Feature Count',
                hovertemplate='<b>%{y}</b><br>Count: %{x:,}<extra></extra>'
            ),
            row=3, col=1
        )

    fig.update_xaxes(title_text="Number of Buildings", row=1, col=1)
    fig.update_xaxes(title_text="Number of Features", row=3, col=1)
    fig.update_yaxes(autorange="reversed", row=1, col=1)
    fig.update_yaxes(autorange="reversed", row=3, col=1)

    fig.update_layout(
        height=1200,
        title_text="Kensington-Chinatown GIS Interactive Dashboard",
        showlegend=False,
        hovermode='closest',
        template='plotly_white'
    )

    chart_html = fig.to_html(include_plotlyjs='cdn', div_id="charts")

    # --- Generate HTML ---
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Kensington GIS Interactive Dashboard</title>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); min-height: 100vh; padding: 20px; }}
            .container {{ max-width: 1200px; margin: 0 auto; background: white; border-radius: 12px; box-shadow: 0 20px 60px rgba(0,0,0,0.3); overflow: hidden; }}
            .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 40px; text-align: center; }}
            .header h1 {{ font-size: 2.5em; margin-bottom: 10px; }}
            .header p {{ font-size: 1.1em; opacity: 0.9; margin-bottom: 15px; }}
            .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 20px; padding: 30px; background: #f8f9fa; }}
            .stat-card {{ background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); text-align: center; }}
            .stat-value {{ font-size: 2em; font-weight: bold; color: #667eea; margin-bottom: 8px; }}
            .stat-label {{ color: #666; font-size: 0.95em; }}
            .content {{ padding: 30px; }}
            .timestamp {{ text-align: center; color: #999; font-size: 0.9em; margin-top: 30px; padding-top: 20px; border-top: 1px solid #eee; }}
            .data-tables {{ margin-top: 40px; }}
            .table-section {{ margin-bottom: 40px; }}
            .table-section h3 {{ color: #333; margin-bottom: 15px; padding-bottom: 10px; border-bottom: 2px solid #667eea; }}
            table {{ width: 100%; border-collapse: collapse; font-size: 0.95em; }}
            th {{ background: #f0f0f0; padding: 12px; text-align: left; font-weight: 600; color: #333; }}
            td {{ padding: 10px 12px; border-bottom: 1px solid #eee; }}
            tr:hover {{ background: #f9f9f9; }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>🗺️ Kensington-Chinatown GIS Dashboard</h1>
                <p>Interactive Spatial Data Analysis</p>
            </div>

            <div class="stats">
                <div class="stat-card">
                    <div class="stat-value">{building_count:,}</div>
                    <div class="stat-label">Buildings</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{road_count:,}</div>
                    <div class="stat-label">Road Segments</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{landuse_count:,}</div>
                    <div class="stat-label">Land Use Features</div>
                </div>
            </div>

            <div class="content">
                <div id="charts">
                    {chart_html}
                </div>

                <div class="data-tables">
                    <div class="table-section">
                        <h3>Building Density Details</h3>
                        <table>
                            <thead><tr><th>Building Class</th><th>Count</th></tr></thead>
                            <tbody>
                                {''.join(f"<tr><td>{row['Building_Class']}</td><td>{row['Count']:,}</td></tr>" for _, row in df_density.iterrows()) if not df_density.empty else "<tr><td colspan='2'>No data</td></tr>"}
                            </tbody>
                        </table>
                    </div>

                    <div class="table-section">
                        <h3>Land Use Summary</h3>
                        <table>
                            <thead><tr><th>Land Use Type</th><th>Count</th></tr></thead>
                            <tbody>
                                {''.join(f"<tr><td>{row['Land_Use_Type']}</td><td>{row['Count']:,}</td></tr>" for _, row in df_landuse.iterrows()) if not df_landuse.empty else "<tr><td colspan='2'>No data</td></tr>"}
                            </tbody>
                        </table>
                    </div>
                </div>

                <div class="timestamp">
                    Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Database: KENSINGTON_PROD.sqlite | CRS: EPSG:2952
                </div>
            </div>
        </div>
    </body>
    </html>
    """

    with open(OUTPUT_HTML, "w", encoding='utf-8') as f:
        f.write(html_content)

    print("[OK] Interactive Report Generation Complete.")

if __name__ == "__main__":
    generate_report()
