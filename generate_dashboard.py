import sqlite3
import pandas as pd
import matplotlib.pyplot as plt
import io
import base64
import os

# Configuration
DB_PATH = r"02_WORKING\04_SQL_DATABASE\KENSINGTON_PROD.sqlite"
OUTPUT_HTML = r"02_WORKING\05_ANALYSIS_OUTPUTS\Kensington_Report.html"

def generate_report():
    print(f"Generating Business Intelligence Report: {OUTPUT_HTML}...")
    os.makedirs(os.path.dirname(OUTPUT_HTML), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)

    # --- Generate Chart 1: Building Density Summary ---
    try:
        df_density = pd.read_sql_query("SELECT Building_Class, Count FROM v_building_density_summary WHERE Building_Class IS NOT NULL ORDER BY Count DESC", conn)

        plt.figure(figsize=(10, 6))
        plt.barh(df_density['Building_Class'], df_density['Count'], color='#2ca02c')
        plt.title('Building Density by Feature Class')
        plt.xlabel('Number of Buildings')
        plt.tight_layout()

        buf = io.BytesIO()
        plt.savefig(buf, format='png')
        buf.seek(0)
        chart1_b64 = base64.b64encode(buf.getvalue()).decode('utf-8')
        plt.close()
        print("  [OK] Building Density Chart generated")
    except Exception as e:
        print(f"  [WARN] Could not generate density chart: {e}")
        chart1_b64 = ""

    # --- Generate Chart 2: Road Network Statistics ---
    try:
        df_roads = pd.read_sql_query("SELECT Road_Class, Percent_of_Network FROM v_road_network_stats ORDER BY Percent_of_Network DESC LIMIT 10", conn)

        plt.figure(figsize=(10, 6))
        plt.pie(df_roads['Percent_of_Network'], labels=df_roads['Road_Class'], autopct='%1.1f%%', startangle=90)
        plt.title('Road Network Distribution (Top 10 Classes)')

        buf = io.BytesIO()
        plt.savefig(buf, format='png')
        buf.seek(0)
        chart2_b64 = base64.b64encode(buf.getvalue()).decode('utf-8')
        plt.close()
        print("  [OK] Road Network Chart generated")
    except Exception as e:
        print(f"  [WARN] Could not generate road chart: {e}")
        chart2_b64 = ""

    # --- Generate Chart 3: Land Use Summary ---
    try:
        df_landuse = pd.read_sql_query("SELECT Land_Use_Type, Count FROM v_land_use_summary ORDER BY Count DESC LIMIT 8", conn)

        plt.figure(figsize=(10, 6))
        plt.barh(df_landuse['Land_Use_Type'], df_landuse['Count'], color='#ff7f0e')
        plt.title('Land Use Distribution (Top 8 Categories)')
        plt.xlabel('Number of Features')
        plt.tight_layout()

        buf = io.BytesIO()
        plt.savefig(buf, format='png')
        buf.seek(0)
        chart3_b64 = base64.b64encode(buf.getvalue()).decode('utf-8')
        plt.close()
        print("  [OK] Land Use Chart generated")
    except Exception as e:
        print(f"  [WARN] Could not generate land use chart: {e}")
        chart3_b64 = ""

    # --- Generate HTML ---
    html_content = f"""
    <html>
    <head>
        <title>Kensington GIS Intelligence Report</title>
        <style>
            body {{ font-family: Arial, sans-serif; margin: 40px; background-color: #f4f4f4; }}
            .container {{ max-width: 1000px; margin: auto; background: white; padding: 20px; box-shadow: 0 0 10px rgba(0,0,0,0.1); }}
            h1 {{ text-align: center; color: #333; }}
            h2 {{ color: #555; border-bottom: 2px solid #ddd; padding-bottom: 10px; }}
            .chart {{ text-align: center; margin-bottom: 40px; }}
            img {{ max-width: 100%; height: auto; }}
            .timestamp {{ text-align: right; color: #999; font-size: 0.9em; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>Kensington-Chinatown GIS Analysis Report</h1>
            <p>Comprehensive spatial data analysis generated from <strong>KENSINGTON_PROD.sqlite</strong>.</p>
            <div class="timestamp">Generated: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}</div>

            <h2>Building Density Analysis</h2>
            <div class="chart">
                <img src="data:image/png;base64,{chart1_b64}" alt="Building Density Chart">
                <p>Distribution of buildings by feature class across the study area.</p>
            </div>

            <h2>Road Network Infrastructure</h2>
            <div class="chart">
                <img src="data:image/png;base64,{chart2_b64}" alt="Road Network Chart">
                <p>Breakdown of road types and their prevalence in the network.</p>
            </div>

            <h2>Land Use Patterns</h2>
            <div class="chart">
                <img src="data:image/png;base64,{chart3_b64}" alt="Land Use Chart">
                <p>Distribution of land use categories across the study area.</p>
            </div>
        </div>
    </body>
    </html>
    """

    with open(OUTPUT_HTML, "w", encoding='utf-8') as f:
        f.write(html_content)

    conn.close()
    print("[OK] Report Generation Complete.")

if __name__ == "__main__":
    generate_report()
