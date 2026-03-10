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
from shapely.geometry import mapping
import zipfile
from pyproj import Transformer

app = Flask(__name__)
DB_PATH = os.environ.get('DB_PATH', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'KENSINGTON_SLIM.sqlite'))

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def get_summary_stats():
    """All stats scoped to Kensington Market perimeter via building_assessment and scoped views."""
    conn = get_db_connection()
    try:
        building_count = conn.execute("SELECT COUNT(*) FROM building_assessment").fetchone()[0]
        vacant_count = conn.execute("SELECT COUNT(*) FROM building_assessment WHERE ba_is_vacant='YES'").fetchone()[0]
        heritage_count = conn.execute("SELECT COUNT(*) FROM building_assessment WHERE ba_has_heritage='YES'").fetchone()[0]
        critical_count = conn.execute("SELECT COUNT(*) FROM building_assessment WHERE ba_risk_band IN ('Critical','High')").fetchone()[0]
        priority_count = conn.execute("SELECT COUNT(*) FROM v_priority_buildings").fetchone()[0]
        avg_condition = conn.execute("SELECT ROUND(AVG(ba_condition_rating),1) FROM building_assessment WHERE ba_condition_rating IS NOT NULL").fetchone()[0] or 0
        streets = conn.execute("SELECT COUNT(DISTINCT ba_street) FROM building_assessment WHERE ba_street IS NOT NULL").fetchone()[0]
        table_count = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%'").fetchone()[0]
        db_size_mb = os.path.getsize(DB_PATH) / (1024 * 1024)

        return {
            'building_count': int(building_count),
            'vacant_count': int(vacant_count),
            'heritage_count': int(heritage_count),
            'critical_count': int(critical_count),
            'priority_count': int(priority_count),
            'avg_condition': float(avg_condition),
            'streets': int(streets),
            'table_count': int(table_count),
            'db_size_mb': round(db_size_mb, 1)
        }
    except Exception as e:
        print(f"Error getting stats: {e}")
        return {k: 0 for k in ['building_count','vacant_count','heritage_count','critical_count','priority_count','avg_condition','streets','table_count','db_size_mb']}
    finally:
        conn.close()

def get_available_tables():
    conn = get_db_connection()
    try:
        tables = pd.read_sql_query(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY name",
            conn
        )
        return tables['name'].tolist()
    finally:
        conn.close()

def get_nav_html(active_page):
    pages = [
        ('/', 'dashboard', 'Dashboard'),
        ('/data', 'data', 'Data Browser'),
        ('/map', 'map', 'Map View'),
        ('/analytics', 'analytics', 'Analytics'),
        ('/crosstab', 'crosstab', 'Cross-Tab'),
    ]
    items = ''
    for url, key, label in pages:
        cls = ' class="active"' if key == active_page else ''
        items += f'<li><a href="{url}"{cls}>{label}</a></li>'
    return f'''<nav>
        <ul>
            {items}
            <li style="margin-left:auto;display:flex;align-items:center;gap:8px;">
                <a href="/export/pdf_report" style="font-size:0.82em;color:#667eea;padding:8px 12px;">PDF Report</a>
                <button id="darkToggle" style="padding:6px 12px;background:none;border:1px solid #ddd;border-radius:4px;cursor:pointer;font-size:0.8em;color:#555;width:auto;">Dark</button>
            </li>
        </ul>
    </nav>'''

def get_theme_css():
    return """
    :root { --bg:#f0f2f5; --card-bg:white; --text:#333; --text-muted:#888; --text-light:#666;
            --border:#f0f0f0; --border-med:#ddd; --header-grad:linear-gradient(135deg,#667eea 0%,#764ba2 100%);
            --table-header:#667eea; --hover-bg:#f5f7ff; --sidebar-bg:white; --input-bg:white; }
    body.dark { --bg:#1a1a2e; --card-bg:#16213e; --text:#e0e0e0; --text-muted:#999; --text-light:#aaa;
                --border:#2a2a4a; --border-med:#3a3a5a; --header-grad:linear-gradient(135deg,#0f3460 0%,#533483 100%);
                --table-header:#0f3460; --hover-bg:#1a1a3e; --sidebar-bg:#16213e; --input-bg:#1a1a2e; }
    body { background: var(--bg); color: var(--text); }
    @media print {
        nav, header, button, .sidebar, .map-toolbar, select, input[type="range"], #darkToggle, .search-box { display:none !important; }
        body { background:white !important; color:black !important; font-size:10pt; }
        .chart-card { break-inside:avoid; box-shadow:none; border:1px solid #ddd; }
        .hero-row,.chart-grid,.chart-grid-3,.compare-grid,.stats-strip { display:block; }
        .hero-card,.chart-card,.strip-card,.compare-card { margin-bottom:12px; width:100% !important; }
        .container { max-width:100%; padding:0; }
        table { font-size:8pt; }
    }
    """

def get_theme_js():
    return """
    (function() {
        var t = document.getElementById('darkToggle');
        if (!t) return;
        if (localStorage.getItem('theme') === 'dark') {
            document.body.classList.add('dark');
            t.textContent = 'Light';
        }
        t.addEventListener('click', function() {
            document.body.classList.toggle('dark');
            var isDark = document.body.classList.contains('dark');
            localStorage.setItem('theme', isDark ? 'dark' : 'light');
            t.textContent = isDark ? 'Light' : 'Dark';
        });
    })();
    """

try:
    import kaleido
    HAS_KALEIDO = True
except ImportError:
    HAS_KALEIDO = False

@app.route('/')
def dashboard():
    conn = get_db_connection()
    stats = get_summary_stats()

    # All queries scoped to Kensington Market via building_assessment and its views
    df_building_type = pd.read_sql_query(
        "SELECT ba_building_type as type, COUNT(*) as count FROM building_assessment WHERE ba_building_type IS NOT NULL GROUP BY ba_building_type ORDER BY count DESC", conn)
    df_condition = pd.read_sql_query(
        "SELECT ba_condition_rating as rating, COUNT(*) as count FROM building_assessment WHERE ba_condition_rating IS NOT NULL GROUP BY ba_condition_rating ORDER BY rating", conn)
    df_risk = pd.read_sql_query(
        "SELECT ba_risk_band as band, COUNT(*) as count FROM building_assessment WHERE ba_risk_band IS NOT NULL GROUP BY ba_risk_band ORDER BY count DESC", conn)
    df_street = pd.read_sql_query(
        "SELECT * FROM v_street_summary ORDER BY building_count DESC LIMIT 12", conn)
    df_commercial = pd.read_sql_query(
        "SELECT ba_street, total_storefronts, active, vacant, occupancy_pct FROM v_commercial_health ORDER BY total_storefronts DESC LIMIT 10", conn)
    df_heritage_risk = pd.read_sql_query(
        "SELECT ba_condition_rating as rating, COUNT(*) as count FROM v_heritage_at_risk WHERE ba_condition_rating IS NOT NULL GROUP BY ba_condition_rating ORDER BY rating", conn)
    df_vacancy = pd.read_sql_query(
        "SELECT ba_street, COUNT(*) as vacant FROM building_assessment WHERE ba_is_vacant='YES' GROUP BY ba_street ORDER BY vacant DESC LIMIT 8", conn)
    df_facade = pd.read_sql_query(
        "SELECT ba_facade_material as material, COUNT(*) as count FROM building_assessment WHERE ba_facade_material IS NOT NULL GROUP BY ba_facade_material ORDER BY count DESC LIMIT 8", conn)
    conn.close()

    # Feature 2: Kensington vs Toronto comparison data
    kc_comparisons = []
    try:
        import csv
        csv_path = r"C:\GDB\neighbourhood-profiles-2021-158-model_kensington_chinatown.csv"
        csv_data = {}
        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            for i, row in enumerate(reader):
                if len(row) >= 2:
                    csv_data[i+1] = {'var': row[0].strip(), 'val': row[1].strip()}
        # Median age: row 36
        kc_median_age = float(csv_data.get(36, {}).get('val', '0'))
        to_median_age = 41.0
        # Median HH income: row 245
        kc_hh_income = float(csv_data.get(245, {}).get('val', '0').replace(',', ''))
        to_hh_income = 84000.0
        # Renter %: row — compute from stats if available, else from CSV
        # Total tenure row 1642-area, let's find from CSV data
        # Use building_assessment stats for renter approximation
        kc_renter_pct = round(stats.get('vacant_count', 0) / max(stats.get('building_count', 1), 1) * 100, 1)
        # Actually, get from DA data we already have
        conn_cmp = get_db_connection()
        try:
            da_tenure = pd.read_sql_query("SELECT SUM(COL148___R) as owners, SUM(COL150___R) as renters, SUM(COL147___R) as total FROM aires_de_diffusion_kensington_chinatown_mtm10", conn_cmp)
            if not da_tenure.empty and da_tenure['total'].iloc[0] > 0:
                kc_renter_pct = round(da_tenure['renters'].iloc[0] / da_tenure['total'].iloc[0] * 100, 1)
        except Exception:
            kc_renter_pct = 65.0
        finally:
            conn_cmp.close()
        to_renter_pct = 47.0
        # Immigrant %: rows 1487 (total=18120), 1489 (immigrants=7680)
        kc_total_pop_imm = float(csv_data.get(1487, {}).get('val', '18120').replace(',', ''))
        kc_immigrants = float(csv_data.get(1489, {}).get('val', '7680').replace(',', ''))
        kc_immigrant_pct = round(kc_immigrants / max(kc_total_pop_imm, 1) * 100, 1) if kc_total_pop_imm > 0 else 42.4
        to_immigrant_pct = 47.0
        # Visible minority %: rows 1642 (total=18120), 1643 (vis min=11405)
        kc_total_vm = float(csv_data.get(1642, {}).get('val', '18120').replace(',', ''))
        kc_vis_min = float(csv_data.get(1643, {}).get('val', '11405').replace(',', ''))
        kc_vis_min_pct = round(kc_vis_min / max(kc_total_vm, 1) * 100, 1) if kc_total_vm > 0 else 63.0
        to_vis_min_pct = 55.0
        # Lone-parent %: row 400 (one-parent=795), row 37 (persons in private HH=18120)
        kc_lone_parent = float(csv_data.get(400, {}).get('val', '795').replace(',', ''))
        # families total row 396 or so
        kc_total_families_row = None
        for ri, rd in csv_data.items():
            if 'Total number of census families' in rd['var'] and ri < 410:
                kc_total_families_row = ri
                break
        kc_total_fam = float(csv_data.get(kc_total_families_row, {}).get('val', '4730').replace(',', '')) if kc_total_families_row else 4730
        kc_lone_pct = round(kc_lone_parent / max(kc_total_fam, 1) * 100, 1)
        to_lone_pct = 17.0

        kc_comparisons = [
            {'label': 'Median Age', 'kc': kc_median_age, 'to': to_median_age, 'fmt': '{:.1f}', 'unit': ' yrs'},
            {'label': 'Median HH Income', 'kc': kc_hh_income, 'to': to_hh_income, 'fmt': '${:,.0f}', 'unit': ''},
            {'label': 'Renter %', 'kc': kc_renter_pct, 'to': to_renter_pct, 'fmt': '{:.1f}%', 'unit': ''},
            {'label': 'Immigrant %', 'kc': kc_immigrant_pct, 'to': to_immigrant_pct, 'fmt': '{:.1f}%', 'unit': ''},
            {'label': 'Visible Minority %', 'kc': kc_vis_min_pct, 'to': to_vis_min_pct, 'fmt': '{:.1f}%', 'unit': ''},
            {'label': 'Lone-Parent %', 'kc': kc_lone_pct, 'to': to_lone_pct, 'fmt': '{:.1f}%', 'unit': ''},
        ]
    except Exception as e:
        print(f"Error loading comparison data: {e}")
        kc_comparisons = []

    # Build comparison cards HTML (new layout: 3-column grid)
    comparison_cards_html = ''
    comparison_chart_html = ''
    if kc_comparisons:
        comparison_cards_html += '<div class="compare-grid">'
        for c in kc_comparisons:
            diff = c['kc'] - c['to']
            diff_pct = round(abs(diff) / max(abs(c['to']), 0.01) * 100, 0)
            arrow = '&#9650;' if diff > 0 else '&#9660;' if diff < 0 else '&#9644;'
            if 'Income' in c['label']:
                arrow_color = '#d62728' if diff < 0 else '#2ca02c'
                arrow_bg = '#fde8e8' if diff < 0 else '#e6f7ec'
            elif 'Age' in c['label']:
                arrow_color = '#667eea'
                arrow_bg = '#e8eaff'
            else:
                arrow_color = '#2ca02c' if diff > 0 else '#d62728'
                arrow_bg = '#e6f7ec' if diff > 0 else '#fde8e8'
            kc_str = c['fmt'].format(c['kc'])
            to_str = c['fmt'].format(c['to'])
            comparison_cards_html += f'''<div class="compare-card">
                <div class="compare-label">{c['label']}</div>
                <div class="compare-row">
                    <div class="compare-side"><div class="tag">K-C</div><div class="val" style="color:#667eea;">{kc_str}</div></div>
                    <div class="compare-arrow" style="color:{arrow_color};background:{arrow_bg};">{arrow} {diff_pct:.0f}%</div>
                    <div class="compare-side"><div class="tag">Toronto</div><div class="val" style="color:#999;">{to_str}</div></div>
                </div>
            </div>'''
        comparison_cards_html += '</div>'

        # Grouped bar chart
        fig_compare = go.Figure()
        labels = [c['label'] for c in kc_comparisons]
        fig_compare.add_trace(go.Bar(name='Kensington-Chinatown', x=labels, y=[c['kc'] for c in kc_comparisons],
                                      marker=dict(color='#667eea', line=dict(width=0)),
                                      hovertemplate='<b>%{x}</b><br>K-C: %{y:,.1f}<extra></extra>'))
        fig_compare.add_trace(go.Bar(name='Toronto Average', x=labels, y=[c['to'] for c in kc_comparisons],
                                      marker=dict(color='#d4d4d4', line=dict(width=0)),
                                      hovertemplate='<b>%{x}</b><br>Toronto: %{y:,.1f}<extra></extra>'))
        fig_compare.update_layout(height=350, template='plotly_white',
                                   barmode='group', showlegend=True,
                                   legend=dict(orientation='h', yanchor='bottom', y=1.02, xanchor='right', x=1),
                                   margin=dict(t=30, b=60, l=60, r=20), yaxis_title='Value')
        chart_compare = fig_compare.to_html(include_plotlyjs=False, div_id="chart-compare", full_html=False)
        comparison_chart_html = f'<div class="chart-card full">{chart_compare}</div>'

    colors_cond = ['#d62728','#ff7f0e','#ffd700','#2ca02c','#1f77b4']
    cond_labels = {1: 'Poor', 2: 'Fair', 3: 'Average', 4: 'Good', 5: 'Excellent'}

    # Chart 1: Building Types (pie) — standalone, no subplots needed for clean legend
    fig1_pie = go.Figure(go.Pie(
        labels=df_building_type['type'] if not df_building_type.empty else [],
        values=df_building_type['count'] if not df_building_type.empty else [],
        marker=dict(colors=['#667eea','#764ba2','#f58231','#42d4f4','#bfef45','#e6194b']),
        textinfo='label+percent', textposition='auto',
        hovertemplate='<b>%{label}</b><br>%{value} buildings (%{percent})<extra></extra>'
    ))
    fig1_pie.update_layout(title='Building Types', height=350, template='plotly_white', margin=dict(t=50, b=20))
    chart_pie = fig1_pie.to_html(include_plotlyjs='cdn', div_id="chart-types", full_html=False)

    # Chart 2: Condition Ratings (bar) — color-coded with legend
    fig1_cond = go.Figure()
    if not df_condition.empty:
        for _, row in df_condition.iterrows():
            r = int(row['rating'])
            fig1_cond.add_trace(go.Bar(
                x=[cond_labels.get(r, str(r))], y=[row['count']],
                name=f"{r} - {cond_labels.get(r, '')}",
                marker=dict(color=colors_cond[r-1]),
                hovertemplate=f"Rating {r} ({cond_labels.get(r, '')})<br>%{{y}} buildings<extra></extra>"
            ))
    fig1_cond.update_layout(title='Condition Ratings', height=350, template='plotly_white',
                            showlegend=True, legend=dict(title='Rating'), barmode='group',
                            xaxis_title='Condition', yaxis_title='Buildings', margin=dict(t=50, b=40))
    chart_cond = fig1_cond.to_html(include_plotlyjs=False, div_id="chart-condition", full_html=False)

    # Chart 3: Risk Bands (bar) — ordered and color-coded with legend
    risk_order = ['Critical','High','Elevated','Moderate','Low']
    risk_colors = {'Critical':'#d62728','High':'#ff7f0e','Elevated':'#ffd700','Moderate':'#2ca02c','Low':'#1f77b4'}
    fig2_risk = go.Figure()
    if not df_risk.empty:
        df_risk['order'] = df_risk['band'].apply(lambda x: risk_order.index(x) if x in risk_order else 99)
        df_risk = df_risk.sort_values('order')
        for _, row in df_risk.iterrows():
            b = row['band']
            fig2_risk.add_trace(go.Bar(
                x=[b], y=[row['count']], name=b,
                marker=dict(color=risk_colors.get(b, '#999')),
                hovertemplate=f"<b>{b}</b><br>%{{y}} buildings<extra></extra>"
            ))
    fig2_risk.update_layout(title='Risk Bands', height=350, template='plotly_white',
                            showlegend=True, legend=dict(title='Risk Level'), barmode='group',
                            xaxis_title='Risk Band', yaxis_title='Buildings', margin=dict(t=50, b=40))
    chart_risk = fig2_risk.to_html(include_plotlyjs=False, div_id="chart-risk", full_html=False)

    # Chart 4: Facade Materials (horizontal bar)
    fig2_facade = go.Figure()
    if not df_facade.empty:
        fig2_facade.add_trace(go.Bar(
            y=df_facade['material'], x=df_facade['count'], orientation='h',
            marker=dict(color='#764ba2'),
            hovertemplate='<b>%{y}</b><br>%{x} buildings<extra></extra>'
        ))
    fig2_facade.update_layout(title='Facade Materials', height=350, template='plotly_white',
                              showlegend=False, xaxis_title='Buildings', margin=dict(t=50, b=40, l=120))
    chart_facade = fig2_facade.to_html(include_plotlyjs=False, div_id="chart-facade", full_html=False)

    # Chart 5: Commercial Occupancy (stacked bar with proper legend)
    fig3_comm = go.Figure()
    if not df_commercial.empty:
        fig3_comm.add_trace(go.Bar(
            y=df_commercial['ba_street'], x=df_commercial['active'], orientation='h',
            name='Active Storefronts', marker=dict(color='#2ca02c'),
            hovertemplate='<b>%{y}</b><br>Active: %{x}<extra></extra>'
        ))
        fig3_comm.add_trace(go.Bar(
            y=df_commercial['ba_street'], x=df_commercial['vacant'], orientation='h',
            name='Vacant Storefronts', marker=dict(color='#d62728'),
            hovertemplate='<b>%{y}</b><br>Vacant: %{x}<extra></extra>'
        ))
    fig3_comm.update_layout(title='Commercial Occupancy by Street', height=400, template='plotly_white',
                            barmode='stack', showlegend=True, legend=dict(title='Status'),
                            xaxis_title='Storefronts', margin=dict(t=50, b=40, l=120))
    chart_comm = fig3_comm.to_html(include_plotlyjs=False, div_id="chart-commercial", full_html=False)

    # Chart 6: Heritage at Risk by Condition
    fig3_heritage = go.Figure()
    if not df_heritage_risk.empty:
        for _, row in df_heritage_risk.iterrows():
            r = int(row['rating'])
            fig3_heritage.add_trace(go.Bar(
                x=[cond_labels.get(r, str(r))], y=[row['count']],
                name=f"{r} - {cond_labels.get(r, '')}",
                marker=dict(color=colors_cond[r-1]),
                hovertemplate=f"Condition {r} ({cond_labels.get(r, '')})<br>%{{y}} heritage buildings<extra></extra>"
            ))
    fig3_heritage.update_layout(title='Heritage Buildings by Condition', height=400, template='plotly_white',
                                showlegend=True, legend=dict(title='Condition'), barmode='group',
                                xaxis_title='Condition', yaxis_title='Heritage Buildings', margin=dict(t=50, b=40))
    chart_heritage = fig3_heritage.to_html(include_plotlyjs=False, div_id="chart-heritage", full_html=False)

    # Street summary table
    street_rows = ''
    if not df_street.empty:
        for _, r in df_street.iterrows():
            risk_color = '#d62728' if r['avg_risk'] > 28 else '#ff7f0e' if r['avg_risk'] > 22 else '#2ca02c'
            cond_color = '#d62728' if r['avg_condition'] < 2.5 else '#ff7f0e' if r['avg_condition'] < 3.2 else '#2ca02c'
            val = f"${r['avg_assessed_value']:,.0f}" if pd.notna(r['avg_assessed_value']) else 'N/A'
            street_rows += f"""<tr>
                <td style="font-weight:600;">{r['ba_street']}</td>
                <td>{r['building_count']}</td>
                <td style="color:{cond_color};font-weight:600;">{r['avg_condition']:.1f}</td>
                <td style="color:{risk_color};font-weight:600;">{r['avg_risk']:.0f}</td>
                <td>{r['buildings_with_issues']}</td>
                <td>{r['vacant_storefronts']}</td>
                <td>{r['heritage_buildings']}</td>
                <td>{r['neglected_count']}</td>
                <td>{val}</td>
            </tr>"""

    # Compute additional KPIs for hero section
    vacancy_rate = round(stats['vacant_count'] / max(stats['building_count'], 1) * 100, 1)
    heritage_pct = round(stats['heritage_count'] / max(stats['building_count'], 1) * 100, 1)
    risk_pct = round(stats['critical_count'] / max(stats['building_count'], 1) * 100, 1)

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Kensington Market Dashboard</title>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            {get_theme_css()}
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: var(--bg); color: var(--text); }}
            header {{ background: var(--header-grad); color: white; padding: 24px 20px; box-shadow: 0 2px 12px rgba(0,0,0,0.15); }}
            header h1 {{ font-size: 1.6em; margin-bottom: 4px; letter-spacing: -0.3px; }}
            header p {{ opacity: 0.85; font-size: 0.9em; }}
            nav {{ background: var(--card-bg); box-shadow: 0 1px 3px rgba(0,0,0,0.1); position: sticky; top: 0; z-index: 100; }}
            nav ul {{ list-style: none; max-width: 1400px; margin: 0 auto; display: flex; gap: 0; }}
            nav a {{ display: block; padding: 14px 20px; color: var(--text-light); text-decoration: none; border-bottom: 3px solid transparent; transition: all 0.2s; font-weight: 500; font-size: 0.92em; }}
            nav a:hover {{ background: var(--hover-bg); border-bottom-color: #667eea; color: var(--text); }}
            nav a.active {{ color: #667eea; border-bottom-color: #667eea; }}
            .container {{ max-width: 1400px; margin: 0 auto; padding: 20px; }}

            /* Hero KPI row */
            .hero-row {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 24px; }}
            .hero-card {{ background: var(--card-bg); border-radius: 10px; padding: 20px 16px; box-shadow: 0 2px 10px rgba(0,0,0,0.06); display: flex; align-items: center; gap: 14px; }}
            .hero-icon {{ width: 50px; height: 50px; border-radius: 12px; display: flex; align-items: center; justify-content: center; font-size: 1.5em; flex-shrink: 0; }}
            .hero-icon.blue {{ background: #e8eaff; color: #667eea; }}
            .hero-icon.green {{ background: #e6f7ec; color: #2ca02c; }}
            .hero-icon.orange {{ background: #fff4e6; color: #ff7f0e; }}
            .hero-icon.red {{ background: #fde8e8; color: #d62728; }}
            .hero-content .hero-value {{ font-size: 1.7em; font-weight: 700; line-height: 1.1; }}
            .hero-content .hero-label {{ font-size: 0.82em; color: var(--text-muted); margin-top: 2px; }}
            .hero-content .hero-sub {{ font-size: 0.75em; color: #aaa; }}

            /* Section blocks */
            .section {{ margin-bottom: 28px; }}
            .section-header {{ display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }}
            .section-header h2 {{ font-size: 1.05em; font-weight: 600; color: #444; }}
            .section-header .section-line {{ flex: 1; height: 2px; background: linear-gradient(90deg, #667eea, transparent); }}

            /* Secondary stats strip */
            .stats-strip {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 24px; }}
            .strip-card {{ background: var(--card-bg); border-radius: 8px; padding: 14px 16px; box-shadow: 0 1px 6px rgba(0,0,0,0.05); text-align: center; border-top: 3px solid #667eea; }}
            .strip-card .strip-val {{ font-size: 1.3em; font-weight: 700; color: var(--text); }}
            .strip-card .strip-lbl {{ font-size: 0.78em; color: var(--text-muted); margin-top: 2px; }}

            /* Chart grid */
            .chart-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }}
            .chart-grid-3 {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 16px; margin-bottom: 16px; }}
            .chart-card {{ background: var(--card-bg); padding: 16px; border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.06); }}
            .chart-card.full {{ grid-column: 1 / -1; }}
            .chart-card h2 {{ font-size: 0.95em; color: #444; margin-bottom: 8px; padding-bottom: 6px; border-bottom: 2px solid #667eea; }}

            /* Comparison section */
            .compare-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 16px; }}
            .compare-card {{ background: var(--card-bg); border-radius: 10px; padding: 16px; box-shadow: 0 2px 10px rgba(0,0,0,0.06); }}
            .compare-label {{ font-weight: 600; color: #444; font-size: 0.9em; margin-bottom: 10px; text-align: center; }}
            .compare-row {{ display: flex; justify-content: space-between; align-items: center; }}
            .compare-side {{ text-align: center; }}
            .compare-side .val {{ font-size: 1.4em; font-weight: 700; }}
            .compare-side .tag {{ font-size: 0.7em; color: #999; text-transform: uppercase; letter-spacing: 0.5px; }}
            .compare-arrow {{ font-size: 1.1em; padding: 4px 8px; border-radius: 6px; font-weight: 600; font-size: 0.8em; }}

            /* Street table */
            .street-table {{ width: 100%; border-collapse: collapse; font-size: 0.88em; }}
            .street-table th {{ background: var(--table-header); color: white; padding: 10px 12px; text-align: left; font-weight: 500; font-size: 0.85em; text-transform: uppercase; letter-spacing: 0.3px; }}
            .street-table td {{ padding: 9px 12px; border-bottom: 1px solid var(--border); }}
            .street-table tr:hover {{ background: var(--hover-bg); }}
            .street-table tr:nth-child(even) {{ background: #fafbff; }}
            .street-table tr:nth-child(even):hover {{ background: #f0f3ff; }}

            @media (max-width: 1000px) {{
                .hero-row {{ grid-template-columns: repeat(2, 1fr); }}
                .chart-grid {{ grid-template-columns: 1fr; }}
                .chart-grid-3 {{ grid-template-columns: 1fr; }}
                .compare-grid {{ grid-template-columns: 1fr; }}
                .stats-strip {{ grid-template-columns: repeat(2, 1fr); }}
            }}
        </style>
    </head>
    <body>
        <header>
            <h1>Kensington Market GIS Dashboard</h1>
            <p>Building Assessment & Urban Analysis &middot; EPSG:2952 (NAD83 Ontario MTM10)</p>
        </header>

        {get_nav_html('dashboard')}

        <div class="container">

            <!-- Hero KPIs -->
            <div class="hero-row">
                <div class="hero-card">
                    <div class="hero-icon blue">&#9962;</div>
                    <div class="hero-content">
                        <div class="hero-value" style="color:#667eea;">{stats['building_count']:,}</div>
                        <div class="hero-label">Buildings Assessed</div>
                        <div class="hero-sub">across {stats['streets']} streets</div>
                    </div>
                </div>
                <div class="hero-card">
                    <div class="hero-icon green">&#9878;</div>
                    <div class="hero-content">
                        <div class="hero-value" style="color:#2ca02c;">{stats['heritage_count']}</div>
                        <div class="hero-label">Heritage Buildings</div>
                        <div class="hero-sub">{heritage_pct}% of total</div>
                    </div>
                </div>
                <div class="hero-card">
                    <div class="hero-icon orange">&#9888;</div>
                    <div class="hero-content">
                        <div class="hero-value" style="color:#ff7f0e;">{stats['vacant_count']}</div>
                        <div class="hero-label">Vacant Storefronts</div>
                        <div class="hero-sub">{vacancy_rate}% vacancy rate</div>
                    </div>
                </div>
                <div class="hero-card">
                    <div class="hero-icon red">&#9888;</div>
                    <div class="hero-content">
                        <div class="hero-value" style="color:#d62728;">{stats['critical_count']}</div>
                        <div class="hero-label">Critical / High Risk</div>
                        <div class="hero-sub">{risk_pct}% of stock</div>
                    </div>
                </div>
            </div>

            <!-- Secondary stats -->
            <div class="stats-strip">
                <div class="strip-card">
                    <div class="strip-val">{stats['priority_count']}</div>
                    <div class="strip-lbl">Priority Buildings</div>
                </div>
                <div class="strip-card">
                    <div class="strip-val">{stats['avg_condition']}</div>
                    <div class="strip-lbl">Avg Condition (1-5)</div>
                </div>
                <div class="strip-card">
                    <div class="strip-val">{stats['table_count']}</div>
                    <div class="strip-lbl">Data Layers</div>
                </div>
                <div class="strip-card">
                    <div class="strip-val">{stats['db_size_mb']:,.0f} MB</div>
                    <div class="strip-lbl">Database Size</div>
                </div>
            </div>

            <!-- Building Stock section -->
            <div class="section">
                <div class="section-header"><h2>Building Stock Overview</h2><div class="section-line"></div></div>
                <div class="chart-grid-3">
                    <div class="chart-card">{chart_pie}</div>
                    <div class="chart-card">{chart_cond}</div>
                    <div class="chart-card">{chart_facade}</div>
                </div>
            </div>

            <!-- Risk & Vacancy section -->
            <div class="section">
                <div class="section-header"><h2>Risk & Vacancy</h2><div class="section-line"></div></div>
                <div class="chart-grid">
                    <div class="chart-card">{chart_risk}</div>
                    <div class="chart-card">{chart_heritage}</div>
                </div>
                <div class="chart-card full">{chart_comm}</div>
            </div>

            <!-- Kensington vs Toronto section -->
            <div class="section">
                <div class="section-header"><h2>Kensington-Chinatown vs Toronto</h2><div class="section-line"></div></div>
                {comparison_cards_html}
                {comparison_chart_html}
            </div>

            <!-- Street-Level Summary -->
            <div class="section">
                <div class="section-header"><h2>Street-Level Summary</h2><div class="section-line"></div></div>
                <div class="chart-card">
                    <table class="street-table">
                        <thead>
                            <tr>
                                <th>Street</th>
                                <th>Buildings</th>
                                <th>Avg Condition</th>
                                <th>Avg Risk</th>
                                <th>With Issues</th>
                                <th>Vacant</th>
                                <th>Heritage</th>
                                <th>Neglected</th>
                                <th>Avg Assessed Value</th>
                            </tr>
                        </thead>
                        <tbody>
                            {street_rows}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
        <script>{get_theme_js()}</script>
    </body>
    </html>
    """
    return html

@app.route('/data')
def data_browser():
    tables = get_available_tables()
    selected_table = request.args.get('table', tables[0] if tables else '')
    limit = request.args.get('limit', 100, type=int)
    offset = request.args.get('offset', 0, type=int)
    search_term = request.args.get('search', '')

    conn = get_db_connection()
    try:
        if selected_table:
            if search_term:
                # Parameterized search: build WHERE clause with ? placeholders
                col_df = pd.read_sql_query(f"SELECT * FROM [{selected_table}] LIMIT 1", conn)
                text_cols = [col for col in col_df.columns if col_df[col].dtype == 'object']
                if text_cols:
                    like_pattern = f"%{search_term}%"
                    where_parts = [f"CAST([{col}] AS TEXT) LIKE ?" for col in text_cols]
                    where_clause = ' OR '.join(where_parts)
                    params = [like_pattern] * len(text_cols)
                    query = f"SELECT * FROM [{selected_table}] WHERE {where_clause} LIMIT ? OFFSET ?"
                    df = pd.read_sql_query(query, conn, params=params + [limit, offset])
                    count_query = f"SELECT COUNT(*) as count FROM [{selected_table}] WHERE {where_clause}"
                    row_count = pd.read_sql_query(count_query, conn, params=params)['count'][0]
                else:
                    df = pd.DataFrame()
                    row_count = 0
            else:
                df = pd.read_sql_query(f"SELECT * FROM [{selected_table}] LIMIT ? OFFSET ?", conn, params=[limit, offset])
                row_count = pd.read_sql_query(f"SELECT COUNT(*) as count FROM [{selected_table}]", conn)['count'][0]

            table_html = df.to_html(classes='data-table', border=0, index=False, table_id='dataTable') if not df.empty else "<p>No rows found</p>"
        else:
            table_html = "<p>No tables available</p>"
            row_count = 0
    finally:
        conn.close()

    table_options = ''.join([f'<option value="{t}"{"" if t != selected_table else " selected"}>{t}</option>' for t in tables])

    # Compute column stats for the stats bar
    col_count = 0
    numeric_count = 0
    text_count = 0
    avg_null_pct = 0
    col_types_json = '{}'
    if selected_table and not df.empty:
        col_count = len(df.columns)
        numeric_cols = df.select_dtypes(include=['number']).columns.tolist()
        text_cols = df.select_dtypes(include=['object']).columns.tolist()
        numeric_count = len(numeric_cols)
        text_count = len(text_cols)
        null_pcts = [(df[c].isnull().sum() / max(len(df), 1) * 100) for c in df.columns]
        avg_null_pct = round(sum(null_pcts) / max(len(null_pcts), 1), 1)
        import json as _json
        _col_types = {}
        for c in df.columns:
            if c in numeric_cols:
                _col_types[c] = 'numeric'
            else:
                _col_types[c] = 'text'
        col_types_json = _json.dumps(_col_types)

    total_pages = max((row_count + limit - 1) // max(limit, 1), 1)
    current_page = offset // max(limit, 1) + 1

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Data Browser - Kensington GIS</title>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            {get_theme_css()}
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: var(--bg); color: var(--text); }}
            header {{ background: var(--header-grad); color: white; padding: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); }}
            header h1 {{ margin-bottom: 5px; }}
            nav {{ background: var(--card-bg); box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
            nav ul {{ list-style: none; max-width: 1600px; margin: 0 auto; display: flex; gap: 0; }}
            nav a {{ display: block; padding: 15px 20px; color: var(--text-light); text-decoration: none; border-bottom: 3px solid transparent; transition: all 0.3s; }}
            nav a.active {{ color: #667eea; border-bottom-color: #667eea; }}
            .container {{ max-width: 1600px; margin: 20px auto; padding: 0 20px; }}
            .controls {{ background: var(--card-bg); padding: 20px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); margin-bottom: 10px; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
            select, input {{ padding: 8px 12px; border: 1px solid var(--border-med); border-radius: 4px; background: var(--input-bg); color: var(--text); }}
            button {{ padding: 8px 16px; background: #667eea; color: white; border: none; border-radius: 4px; cursor: pointer; }}
            button:hover {{ background: #764ba2; }}
            button:disabled {{ background: #ccc; cursor: default; }}
            .stats-bar {{ background: var(--card-bg); padding: 10px 20px; border-radius: 8px; box-shadow: 0 1px 4px rgba(0,0,0,0.06); margin-bottom: 10px; display: flex; gap: 20px; align-items: center; font-size: 0.85em; color: var(--text-light); flex-wrap: wrap; }}
            .stats-bar .stat-item {{ display: flex; align-items: center; gap: 4px; }}
            .stats-bar .stat-item strong {{ color: #667eea; }}
            .table-scroll {{ background: var(--card-bg); border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.08); max-height: 65vh; overflow: auto; }}
            .data-table table {{ width: 100%; border-collapse: collapse; font-size: 0.85em; }}
            .data-table th {{ background: var(--table-header); color: white; padding: 10px 12px; text-align: left; font-weight: 500; position: sticky; top: 0; z-index: 2; cursor: pointer; user-select: none; white-space: nowrap; }}
            .data-table th:hover {{ background: #5a6fd6; }}
            .data-table th .sort-arrow {{ font-size: 0.7em; margin-left: 4px; opacity: 0.6; }}
            .data-table th .sort-arrow.active {{ opacity: 1; }}
            .data-table th .type-badge {{ display: inline-block; font-size: 0.65em; padding: 1px 4px; border-radius: 3px; background: rgba(255,255,255,0.25); margin-right: 4px; vertical-align: middle; font-weight: normal; }}
            .data-table td {{ padding: 7px 12px; border-bottom: 1px solid #eee; }}
            .data-table tbody tr:nth-child(even) {{ background: #f8f9ff; }}
            .data-table tbody tr:nth-child(odd) {{ background: #fff; }}
            .data-table tbody tr:hover {{ background: var(--hover-bg); }}
            .data-table tr.filter-hidden {{ display: none; }}
            .col-filter {{ width: 100%; padding: 4px 6px; border: 1px solid #ddd; border-radius: 3px; font-size: 0.8em; margin-top: 4px; }}
            .info {{ margin-top: 10px; padding: 10px; background: #e8f4f8; border-left: 4px solid #667eea; border-radius: 4px; }}
            .pagination {{ display: flex; gap: 8px; align-items: center; margin-top: 10px; flex-wrap: wrap; }}
            .pagination button {{ width: auto; }}
            .pagination .page-info {{ font-size: 0.9em; color: #555; }}
            .col-tooltip {{ position: absolute; background: #333; color: #fff; padding: 6px 10px; border-radius: 4px; font-size: 0.8em; z-index: 100; pointer-events: none; max-width: 250px; white-space: pre-line; }}
        </style>
    </head>
    <body>
        <header>
            <h1>Data Browser</h1>
            <p>Browse and explore spatial tables from KENSINGTON_PROD.sqlite</p>
        </header>

        {get_nav_html('data')}

        <div class="container">
            <div class="controls">
                <label for="table">Table:</label>
                <select id="tableSelect" data-table="{selected_table}" data-limit="{limit}" data-search="{search_term}" data-offset="{offset}" data-rowcount="{row_count}" data-totalpages="{total_pages}">
                    {table_options}
                </select>
                <label for="search">Search:</label>
                <input type="text" id="search" placeholder="Server-side filter..." value="{search_term}">
                <label for="limit">Rows:</label>
                <input type="number" id="limit" value="{limit}" min="10" max="10000">
                <button id="btnExportCsv" data-table="{selected_table}" data-limit="{limit}" data-search="{search_term}">CSV</button>
                <button id="btnExportGeojson" data-table="{selected_table}" data-limit="{limit}" data-search="{search_term}">GeoJSON</button>
                <button id="btnExportShp" data-table="{selected_table}" data-limit="{limit}" data-search="{search_term}">Shapefile</button>
            </div>

            <div class="stats-bar">
                <div class="stat-item"><strong>{col_count}</strong> columns</div>
                <div class="stat-item"><span style="background:#667eea;color:#fff;padding:1px 5px;border-radius:3px;font-size:0.85em;">#</span>&nbsp;<strong>{numeric_count}</strong> numeric</div>
                <div class="stat-item"><span style="background:#764ba2;color:#fff;padding:1px 5px;border-radius:3px;font-size:0.85em;">T</span>&nbsp;<strong>{text_count}</strong> text</div>
                <div class="stat-item">Avg null: <strong>{avg_null_pct}%</strong></div>
                <div class="stat-item">Rows loaded: <strong>{min(limit, row_count):,}</strong> of <strong>{row_count:,}</strong></div>
            </div>

            <div class="table-scroll data-table">
                {table_html}
            </div>

            <div class="info">
                <strong>{selected_table}</strong> | Total rows: {row_count:,} | Showing offset {offset} to {min(offset + limit, row_count):,} of {row_count:,}
            </div>
            <div class="pagination">
                <button id="btnFirst" {"disabled" if offset == 0 else ""}>&#8676; First</button>
                <button id="btnPrev" {"disabled" if offset == 0 else ""}>&#8592; Previous</button>
                <span class="page-info">Page <strong>{current_page}</strong> of <strong>{total_pages}</strong></span>
                <button id="btnNext" {"disabled" if offset + limit >= row_count else ""}>Next &#8594;</button>
                <button id="btnLast" {"disabled" if offset + limit >= row_count else ""}>Last &#8677;</button>
            </div>
        </div>

        <script>
        (function() {{
            var tbl = document.getElementById('tableSelect');
            var searchInput = document.getElementById('search');
            var limitInput = document.getElementById('limit');
            var currentTable = tbl.getAttribute('data-table');
            var currentLimit = parseInt(tbl.getAttribute('data-limit'));
            var currentSearch = tbl.getAttribute('data-search');
            var currentOffset = parseInt(tbl.getAttribute('data-offset'));
            var totalRows = parseInt(tbl.getAttribute('data-rowcount'));
            var totalPages = parseInt(tbl.getAttribute('data-totalpages'));
            var colTypes = {col_types_json};

            function navigate(params) {{
                var t = params.table || currentTable;
                var l = params.limit || currentLimit;
                var s = params.search !== undefined ? params.search : currentSearch;
                var o = params.offset !== undefined ? params.offset : 0;
                var url = '/data?table=' + encodeURIComponent(t) + '&limit=' + l + '&offset=' + o;
                if (s) url += '&search=' + encodeURIComponent(s);
                window.location.href = url;
            }}

            tbl.addEventListener('change', function() {{ navigate({{table: this.value, offset: 0}}); }});
            searchInput.addEventListener('keypress', function(e) {{
                if (e.key === 'Enter') navigate({{search: this.value, offset: 0}});
            }});
            limitInput.addEventListener('change', function() {{ navigate({{limit: this.value, offset: 0}}); }});

            document.getElementById('btnExportCsv').addEventListener('click', function() {{
                var url = '/export/csv/' + currentTable + '?limit=' + currentLimit;
                if (currentSearch) url += '&search=' + encodeURIComponent(currentSearch);
                window.location.href = url;
            }});
            document.getElementById('btnExportGeojson').addEventListener('click', function() {{
                var url = '/export/geojson/' + currentTable + '?limit=' + currentLimit;
                if (currentSearch) url += '&search=' + encodeURIComponent(currentSearch);
                window.location.href = url;
            }});
            document.getElementById('btnExportShp').addEventListener('click', function() {{
                var url = '/export/shapefile/' + currentTable + '?limit=' + currentLimit;
                if (currentSearch) url += '&search=' + encodeURIComponent(currentSearch);
                window.location.href = url;
            }});

            document.getElementById('btnFirst').addEventListener('click', function() {{ navigate({{offset: 0}}); }});
            document.getElementById('btnPrev').addEventListener('click', function() {{
                var newOff = Math.max(0, currentOffset - currentLimit);
                navigate({{offset: newOff}});
            }});
            document.getElementById('btnNext').addEventListener('click', function() {{
                navigate({{offset: currentOffset + currentLimit}});
            }});
            document.getElementById('btnLast').addEventListener('click', function() {{
                var lastOff = Math.max(0, (totalPages - 1) * currentLimit);
                navigate({{offset: lastOff}});
            }});

            // Per-column client-side filters, sorting, type badges, and tooltips
            var dataTable = document.getElementById('dataTable');
            var sortCol = -1;
            var sortAsc = true;
            var colStatsCache = null;

            if (dataTable) {{
                var headerRow = dataTable.querySelector('thead tr');
                if (headerRow) {{
                    var ths = headerRow.querySelectorAll('th');
                    ths.forEach(function(th, idx) {{
                        var colName = th.textContent.trim();
                        var ct = colTypes[colName] || 'text';
                        var badge = ct === 'numeric' ? '<span class="type-badge">#</span>' : '<span class="type-badge">T</span>';
                        th.innerHTML = badge + colName + ' <span class="sort-arrow" data-col-idx="' + idx + '">&#9650;&#9660;</span>';
                        th.setAttribute('data-col-idx', idx);
                        th.setAttribute('data-col-name', colName);
                        th.addEventListener('click', function() {{
                            var ci = parseInt(this.getAttribute('data-col-idx'));
                            if (sortCol === ci) {{ sortAsc = !sortAsc; }} else {{ sortCol = ci; sortAsc = true; }}
                            sortTable(ci, sortAsc);
                            document.querySelectorAll('.sort-arrow').forEach(function(a) {{ a.classList.remove('active'); a.innerHTML = '&#9650;&#9660;'; }});
                            var arrow = this.querySelector('.sort-arrow');
                            arrow.classList.add('active');
                            arrow.innerHTML = sortAsc ? '&#9650;' : '&#9660;';
                        }});
                        th.addEventListener('mouseenter', function(e) {{ showColTooltip(e, this.getAttribute('data-col-name')); }});
                        th.addEventListener('mouseleave', function() {{ hideColTooltip(); }});
                    }});

                    var filterRow = document.createElement('tr');
                    filterRow.style.background = '#fafafa';
                    ths.forEach(function(th, idx) {{
                        var td = document.createElement('th');
                        td.style.padding = '4px';
                        td.style.background = '#f0f0f0';
                        var inp = document.createElement('input');
                        inp.type = 'text';
                        inp.className = 'col-filter';
                        inp.placeholder = 'Filter...';
                        inp.setAttribute('data-col-idx', idx);
                        inp.addEventListener('input', applyColumnFilters);
                        inp.addEventListener('click', function(e) {{ e.stopPropagation(); }});
                        td.appendChild(inp);
                        filterRow.appendChild(td);
                    }});
                    headerRow.parentNode.insertBefore(filterRow, headerRow.nextSibling);
                }}
            }}

            function sortTable(colIdx, ascending) {{
                if (!dataTable) return;
                var tbody = dataTable.querySelector('tbody');
                if (!tbody) return;
                var rows = Array.from(tbody.querySelectorAll('tr'));
                rows.sort(function(a, b) {{
                    var cellA = a.querySelectorAll('td')[colIdx];
                    var cellB = b.querySelectorAll('td')[colIdx];
                    if (!cellA || !cellB) return 0;
                    var va = cellA.textContent.trim();
                    var vb = cellB.textContent.trim();
                    var na = parseFloat(va); var nb = parseFloat(vb);
                    if (!isNaN(na) && !isNaN(nb)) return ascending ? na - nb : nb - na;
                    return ascending ? va.localeCompare(vb) : vb.localeCompare(va);
                }});
                rows.forEach(function(r) {{ tbody.appendChild(r); }});
            }}

            function applyColumnFilters() {{
                var filters = [];
                document.querySelectorAll('.col-filter').forEach(function(inp) {{
                    filters.push({{idx: parseInt(inp.getAttribute('data-col-idx')), val: inp.value.toLowerCase()}});
                }});
                var rows = dataTable.querySelectorAll('tbody tr');
                rows.forEach(function(row) {{
                    var visible = true;
                    var cells = row.querySelectorAll('td');
                    filters.forEach(function(f) {{
                        if (f.val && cells[f.idx]) {{
                            if ((cells[f.idx].textContent || '').toLowerCase().indexOf(f.val) < 0) visible = false;
                        }}
                    }});
                    row.classList.toggle('filter-hidden', !visible);
                }});
            }}

            var tooltipEl = null;
            function showColTooltip(e, colName) {{
                if (!colStatsCache) {{
                    fetch('/api/table_stats/' + encodeURIComponent(currentTable))
                        .then(function(r) {{ return r.json(); }})
                        .then(function(data) {{ if (!data.error) {{ colStatsCache = data; displayTooltip(e, colName); }} }})
                        .catch(function() {{}});
                    return;
                }}
                displayTooltip(e, colName);
            }}
            function displayTooltip(e, colName) {{
                hideColTooltip();
                var stats = colStatsCache[colName];
                if (!stats) return;
                tooltipEl = document.createElement('div');
                tooltipEl.className = 'col-tooltip';
                var lines = ['Type: ' + stats.type, 'Null: ' + stats.null_pct + '%'];
                if (stats.type === 'NUMBER') {{
                    if (stats.min !== null) lines.push('Min: ' + stats.min.toLocaleString());
                    if (stats.max !== null) lines.push('Max: ' + stats.max.toLocaleString());
                    if (stats.mean !== null) lines.push('Mean: ' + stats.mean.toLocaleString(undefined, {{maximumFractionDigits:2}}));
                }} else {{
                    if (stats.distinct !== undefined) lines.push('Distinct: ' + stats.distinct);
                }}
                tooltipEl.textContent = lines.join('\n');
                tooltipEl.style.left = e.pageX + 10 + 'px';
                tooltipEl.style.top = e.pageY + 10 + 'px';
                document.body.appendChild(tooltipEl);
            }}
            function hideColTooltip() {{
                if (tooltipEl) {{ tooltipEl.remove(); tooltipEl = null; }}
            }}
        }})();
        </script>
        <script>{get_theme_js()}</script>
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
            "SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY type, name",
            conn
        )
        table_list = spatial_tables['name'].tolist()
        table_types = dict(zip(spatial_tables['name'], spatial_tables['type']))
    finally:
        conn.close()

    # Create table options for dropdown, grouped by type
    tables = [t for t in table_list if table_types[t] == 'table']
    views = [t for t in table_list if table_types[t] == 'view']
    table_options = '<optgroup label="Tables">'
    table_options += ''.join([f'<option value="{t}">{t}</option>' for t in tables])
    table_options += '</optgroup>'
    if views:
        table_options += '<optgroup label="Views">'
        table_options += ''.join([f'<option value="{t}">{t}</option>' for t in views])
        table_options += '</optgroup>'

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Map View - Kensington GIS</title>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">
        <script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet.markercluster/1.5.1/MarkerCluster.min.css">
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet.markercluster/1.5.1/MarkerCluster.Default.min.css">
        <script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet.markercluster/1.5.1/leaflet.markercluster.min.js"></script>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet.draw/1.0.4/leaflet.draw.css">
        <script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet.draw/1.0.4/leaflet.draw.js"></script>
        <script src="https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js"></script>
        <script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet.heat/0.2.0/leaflet-heat.js"></script>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            {get_theme_css()}
            html, body {{ height: 100%; }}
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: var(--bg); color: var(--text); }}
            header {{ background: var(--header-grad); color: white; padding: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); }}
            header h1 {{ margin-bottom: 5px; }}
            nav {{ background: var(--card-bg); box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
            nav ul {{ list-style: none; display: flex; gap: 0; }}
            nav a {{ display: block; padding: 15px 20px; color: var(--text-light); text-decoration: none; border-bottom: 3px solid transparent; }}
            nav a.active {{ color: #667eea; border-bottom-color: #667eea; }}
            .map-container {{ display: flex; height: calc(100vh - 130px); }}
            #map {{ flex: 1; min-height: 400px; }}
            .sidebar {{ width: 400px; background: var(--sidebar-bg); box-shadow: -2px 0 8px rgba(0,0,0,0.1); overflow-y: auto; padding: 15px; }}
            .sidebar h3 {{ color: #667eea; margin-bottom: 10px; margin-top: 15px; font-size: 0.9em; }}
            .sidebar h3:first-child {{ margin-top: 0; }}
            select {{ width: 100%; padding: 8px; border: 1px solid var(--border-med); border-radius: 4px; margin-bottom: 10px; font-size: 0.85em; background: var(--input-bg); color: var(--text); }}
            button {{ width: 100%; padding: 10px; background: #667eea; color: white; border: none; border-radius: 4px; cursor: pointer; margin-bottom: 10px; font-size: 0.9em; }}
            button:hover {{ background: #764ba2; }}
            .layer-item {{ display: flex; align-items: center; gap: 8px; margin-bottom: 8px; font-size: 0.9em; }}
            .layer-item input[type="checkbox"] {{ cursor: pointer; }}
            .feature-count {{ background: #f0f0f0; padding: 8px; border-radius: 4px; font-size: 0.85em; color: #666; margin-bottom: 10px; }}
            .color-legend {{ font-size: 0.85em; }}
            .color-box {{ display: inline-block; width: 16px; height: 16px; margin-right: 5px; border-radius: 2px; vertical-align: middle; }}
            .map-toolbar {{ display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }}
            .map-toolbar button {{ width: auto; padding: 6px 10px; font-size: 0.78em; margin: 0; }}
            .map-toolbar button.active {{ background: #764ba2; }}
            .coord-display {{ position: absolute; bottom: 6px; left: 420px; z-index: 1000; background: rgba(255,255,255,0.9); padding: 4px 10px; border-radius: 4px; font-size: 0.78em; color: #555; box-shadow: 0 1px 4px rgba(0,0,0,0.15); pointer-events: none; }}
            .measure-result {{ background: #fff3cd; border: 1px solid #ffc107; padding: 8px 12px; border-radius: 6px; font-size: 0.85em; margin-bottom: 10px; display: none; }}
            .measure-result .close-measure {{ float: right; cursor: pointer; color: #999; font-weight: bold; }}
            .search-box {{ position: relative; margin-bottom: 10px; }}
            .search-box input {{ width: 100%; padding: 8px 30px 8px 8px; border: 1px solid #ddd; border-radius: 4px; font-size: 0.85em; }}
            .search-box .search-icon {{ position: absolute; right: 8px; top: 50%; transform: translateY(-50%); color: #999; font-size: 0.9em; }}
            .search-results {{ position: absolute; top: 100%; left: 0; right: 0; background: white; border: 1px solid #ddd; border-top: none; border-radius: 0 0 4px 4px; max-height: 200px; overflow-y: auto; z-index: 10; display: none; }}
            .search-results div {{ padding: 8px; font-size: 0.82em; cursor: pointer; border-bottom: 1px solid #f0f0f0; }}
            .search-results div:hover {{ background: #f0f4ff; }}
            #map {{ position: relative; }}
        </style>
    </head>
    <body>
        <header>
            <h1>🗺️ Interactive Map View</h1>
            <p>Explore spatial data with layer controls | EPSG:2952</p>
        </header>

        {get_nav_html('map')}

        <div class="map-container">
            <div id="map"></div>
            <div class="sidebar">
                <h3>Search Address</h3>
                <div class="search-box">
                    <input type="text" id="addressSearch" placeholder="Search buildings by address...">
                    <span class="search-icon">&#128269;</span>
                    <div class="search-results" id="searchResults"></div>
                </div>

                <h3>Tools</h3>
                <div class="map-toolbar">
                    <button id="btnZoomKensington" title="Zoom to Kensington Market">Zoom to KM</button>
                    <button id="btnMeasureDist" title="Measure distance">Measure</button>
                    <button id="btnMeasureArea" title="Measure area">Area</button>
                    <button id="btnClearDraw" title="Clear drawings">Clear</button>
                    <button id="btnFullscreen" title="Toggle fullscreen">Fullscreen</button>
                    <button id="btnExportPng" title="Export map as PNG">Export PNG</button>
                </div>
                <div class="measure-result" id="measureResult">
                    <span class="close-measure" id="closeMeasure">&#10005;</span>
                    <span id="measureText"></span>
                </div>

                <h3>Basemap</h3>
                <select id="basemapSelect" onchange="switchBasemap(this.value)">
                    <option value="OpenStreetMap">OpenStreetMap</option>
                    <option value="OSM Topo">OSM Topo</option>
                    <option value="CartoDB Positron">CartoDB Positron</option>
                    <option value="CartoDB Dark">CartoDB Dark</option>
                    <option value="CartoDB Voyager">CartoDB Voyager</option>
                    <option value="Esri World Imagery">Esri Satellite</option>
                    <option value="Esri World Topo">Esri Topo</option>
                    <option value="Stamen Toner Lite">Stamen Toner Lite</option>
                    <option value="Stamen Watercolor">Stamen Watercolor</option>
                    <option value="None">None (blank)</option>
                </select>

                <h3>Load Layers</h3>
                <select id="tableSelect">
                    <option value="">Select a table...</option>
                    {table_options}
                </select>
                <button id="btnLoadLayer">Load Layer</button>

                <h3>Quick Presets</h3>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;">
                    <button class="preset-btn" data-preset="heritage_risk" style="font-size:0.8em;padding:7px;">Heritage Risk</button>
                    <button class="preset-btn" data-preset="gentrification" style="font-size:0.8em;padding:7px;">Gentrification</button>
                    <button class="preset-btn" data-preset="construction_era" style="font-size:0.8em;padding:7px;">Construction Era</button>
                    <button class="preset-btn" data-preset="zoning" style="font-size:0.8em;padding:7px;">Zoning</button>
                </div>

                <h3>Heatmap</h3>
                <select id="heatmapField">
                    <option value="">Select metric...</option>
                    <option value="ba_risk_score">Risk Score</option>
                    <option value="ba_condition_rating">Condition (inverse)</option>
                    <option value="CVA_2024">Assessed Value</option>
                    <option value="ba_is_vacant">Vacancy</option>
                    <option value="AIRBNB_DENSITY_75M">Airbnb Density</option>
                </select>
                <div style="display:flex;gap:6px;">
                    <button id="btnShowHeatmap" style="font-size:0.8em;padding:7px;">Show</button>
                    <button id="btnRemoveHeatmap" style="font-size:0.8em;padding:7px;background:#999;">Remove</button>
                </div>

                <h3>Buffer Analysis</h3>
                <div>
                    <label style="font-size:0.8em;color:#555;">Radius (m):</label>
                    <input type="range" id="bufferRadius" min="25" max="500" value="100" style="width:100%;">
                    <span id="bufferRadiusLabel" style="font-size:0.8em;">100m</span>
                    <button id="btnRunBuffer" style="font-size:0.8em;padding:7px;">Analyze Selected Building</button>
                </div>
                <div id="bufferResults" style="font-size:0.82em;color:#666;"></div>

                <h3>Census Overlay</h3>
                <div>
                    <label style="font-size:0.8em;color:#555;">Theme:</label>
                    <select id="censusThemeSelect" style="margin-bottom:6px;">
                        <option value="">Select theme...</option>
                        <option value="Population">Population</option>
                        <option value="Age">Age</option>
                        <option value="Income">Income</option>
                        <option value="Housing">Housing</option>
                        <option value="Language">Language</option>
                    </select>
                    <label style="font-size:0.8em;color:#555;">Variable:</label>
                    <select id="censusVarSelect" style="margin-bottom:6px;">
                        <option value="">Select variable...</option>
                    </select>
                    <label style="font-size:0.8em;color:#555;">Opacity:</label>
                    <input type="range" id="censusOpacity" min="10" max="90" value="60" style="width:100%;margin-bottom:6px;">
                    <div style="display:flex;gap:6px;">
                        <button id="btnShowOverlay" style="font-size:0.8em;padding:7px;">Show Overlay</button>
                        <button id="btnRemoveOverlay" style="font-size:0.8em;padding:7px;background:#999;">Remove Overlay</button>
                    </div>
                </div>

                <h3>Active Layers</h3>
                <div id="layerList"></div>

                <h3>Legend</h3>
                <div id="colorLegend" class="color-legend">
                    <p style="color: #999; font-size: 0.85em;">Load layers to see colors</p>
                </div>

                <h3>Feature Stats</h3>
                <div id="featureStats" style="font-size:0.82em;color:#666;margin-bottom:10px;">
                    <p>No layers loaded</p>
                </div>

                <h3>Map Info</h3>
                <div style="font-size: 0.85em; color: #666;">
                    <strong>Kensington Market</strong><br>
                    CRS: EPSG:2952 (MTM10)<br>
                    <em>Click features for details</em>
                </div>
            </div>
        </div>
        <div class="coord-display" id="coordDisplay">Lat: —, Lng: —</div>

        <script>
            var map = L.map('map').setView([43.655, -79.402], 14);

            var basemaps = {{
                'OpenStreetMap': L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
                    attribution: '&copy; OpenStreetMap contributors', maxZoom: 19
                }}),
                'OSM Topo': L.tileLayer('https://{{s}}.tile.opentopomap.org/{{z}}/{{x}}/{{y}}.png', {{
                    attribution: '&copy; OpenTopoMap', maxZoom: 17
                }}),
                'CartoDB Positron': L.tileLayer('https://{{s}}.basemaps.cartocdn.com/light_all/{{z}}/{{x}}/{{y}}@2x.png', {{
                    attribution: '&copy; CartoDB', maxZoom: 20
                }}),
                'CartoDB Dark': L.tileLayer('https://{{s}}.basemaps.cartocdn.com/dark_all/{{z}}/{{x}}/{{y}}@2x.png', {{
                    attribution: '&copy; CartoDB', maxZoom: 20
                }}),
                'CartoDB Voyager': L.tileLayer('https://{{s}}.basemaps.cartocdn.com/rastertiles/voyager/{{z}}/{{x}}/{{y}}@2x.png', {{
                    attribution: '&copy; CartoDB', maxZoom: 20
                }}),
                'Esri World Imagery': L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{{z}}/{{y}}/{{x}}', {{
                    attribution: '&copy; Esri', maxZoom: 19
                }}),
                'Esri World Topo': L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{{z}}/{{y}}/{{x}}', {{
                    attribution: '&copy; Esri', maxZoom: 19
                }}),
                'Stamen Toner Lite': L.tileLayer('https://tiles.stadiamaps.com/tiles/stamen_toner_lite/{{z}}/{{x}}/{{y}}@2x.png', {{
                    attribution: '&copy; Stamen/Stadia', maxZoom: 20
                }}),
                'Stamen Watercolor': L.tileLayer('https://tiles.stadiamaps.com/tiles/stamen_watercolor/{{z}}/{{x}}/{{y}}.jpg', {{
                    attribution: '&copy; Stamen/Stadia', maxZoom: 16
                }}),
                'None': L.tileLayer('')
            }};
            var currentBasemap = basemaps['OpenStreetMap'];
            currentBasemap.addTo(map);

            function switchBasemap(name) {{
                if (currentBasemap) map.removeLayer(currentBasemap);
                if (basemaps[name]) {{
                    currentBasemap = basemaps[name];
                    currentBasemap.addTo(map);
                }} else {{
                    currentBasemap = null;
                }}
            }}

            var activeLayers = {{}};
            var layerControl = L.control.layers(basemaps, {{}}).addTo(map);
            var markerClusters = {{}};
            var layerColors = {{}};
            var colorIndex = 0;
            var colorPalette = [
                '#e6194b', '#3cb44b', '#4363d8', '#f58231', '#911eb4',
                '#42d4f4', '#f032e6', '#bfef45', '#fabed4', '#469990',
                '#dcbeff', '#9A6324', '#800000', '#aaffc3', '#808000',
                '#000075', '#a9a9a9', '#e6beff', '#ffe119', '#ff6961'
            ];
            var layerColorIndex = 0;

            // Store raw geojson and state per layer
            var layerData = {{}};       // table -> geojson
            var layerColorField = {{}};  // table -> field name or null
            var layerColorMaps = {{}};   // table -> {{ value: color }}
            var layerBaseColor = {{}};   // table -> default single color

            function nextColor() {{
                var c = colorPalette[layerColorIndex % colorPalette.length];
                layerColorIndex++;
                return c;
            }}

            function buildColorMap(geojson, field) {{
                var vals = {{}};
                geojson.features.forEach(function(f) {{
                    var v = f.properties[field];
                    if (v === null || v === undefined) v = '(null)';
                    vals[v] = true;
                }});
                var unique = Object.keys(vals).sort();
                var cm = {{}};
                unique.forEach(function(v, i) {{
                    cm[v] = colorPalette[i % colorPalette.length];
                }});
                return cm;
            }}

            function getFeatureColor(table, feature) {{
                var field = layerColorField[table];
                if (field && layerColorMaps[table]) {{
                    var v = feature.properties[field];
                    if (v === null || v === undefined) v = '(null)';
                    return layerColorMaps[table][v] || '#999';
                }}
                return layerBaseColor[table] || '#4363d8';
            }}

            function styleForFeature(table, feature) {{
                var color = getFeatureColor(table, feature);
                var gt = feature.geometry ? feature.geometry.type : '';
                if (gt === 'Point' || gt === 'MultiPoint') {{
                    return {{ radius: 6, fillColor: color, color: '#fff', weight: 1.5, opacity: 1, fillOpacity: 0.85 }};
                }} else if (gt === 'LineString' || gt === 'MultiLineString') {{
                    return {{ color: color, weight: 3, opacity: 0.8 }};
                }} else if (gt === 'Polygon' || gt === 'MultiPolygon') {{
                    return {{ color: color, weight: 2, opacity: 0.8, fillColor: color, fillOpacity: 0.3 }};
                }}
                return {{ color: color, weight: 1, opacity: 0.8 }};
            }}

            function renderLayer(table) {{
                // Remove existing
                if (activeLayers[table]) {{
                    map.removeLayer(activeLayers[table]);
                }}

                var geojson = layerData[table];
                var hasPoints = false;

                var layer = L.geoJSON(geojson, {{
                    onEachFeature: function(feature, lyr) {{
                        var props = feature.properties;
                        if (table === 'building_assessment' && props.id) {{
                            lyr.on('click', function() {{
                                var clickedLyr = lyr;
                                fetch('/api/building/' + props.id)
                                    .then(function(r) {{ return r.json(); }})
                                    .then(function(data) {{
                                        if (data.error) return;
                                        showBuildingDetail(data, clickedLyr);
                                    }});
                            }});
                        }} else {{
                            var html = '<div style="font-size:0.85em;max-height:250px;overflow-y:auto;"><strong>' + table + '</strong><br>';
                            for (var key in props) {{
                                var val = props[key];
                                if (val !== null && val !== '') {{
                                    if (typeof val === 'string' && val.length > 60) val = val.substring(0,60) + '...';
                                    var highlight = (key === layerColorField[table]) ? 'background:#ffffcc;' : '';
                                    html += '<span style="' + highlight + '"><strong>' + key + ':</strong> ' + val + '</span><br>';
                                }}
                            }}
                            html += '</div>';
                            lyr.bindPopup(html);
                        }}
                    }},
                    pointToLayer: function(feature, latlng) {{
                        hasPoints = true;
                        return L.circleMarker(latlng, styleForFeature(table, feature));
                    }},
                    style: function(feature) {{
                        return styleForFeature(table, feature);
                    }}
                }});

                layer.addTo(map);
                activeLayers[table] = layer;

                updateLayerList();
                updateLegend();
            }}

            function loadLayer(evt) {{
                var table = document.getElementById('tableSelect').value;
                var btn = evt ? evt.target : document.getElementById('btnLoadLayer');
                if (!table) {{ alert('Please select a table'); return; }}

                btn.disabled = true;
                btn.textContent = 'Loading...';

                fetch('/api/map_geojson/' + table + '?limit=50000')
                    .then(function(r) {{ return r.json(); }})
                    .then(function(geojson) {{
                        if (geojson.error) {{ alert(geojson.error); return; }}

                        layerData[table] = geojson;
                        layerBaseColor[table] = nextColor();
                        layerColorField[table] = null;
                        layerColorMaps[table] = null;

                        renderLayer(table);

                        // Zoom to bounds
                        var bounds = activeLayers[table].getBounds();
                        if (bounds && bounds.isValid()) {{
                            map.fitBounds(bounds, {{ padding: [50, 50] }});
                        }}

                        btn.disabled = false;
                        btn.textContent = 'Load Layer';
                    }})
                    .catch(function(err) {{
                        alert('Error: ' + err.message);
                        btn.disabled = false;
                        btn.textContent = 'Load Layer';
                    }});
            }}

            function getFieldsForTable(table) {{
                var geojson = layerData[table];
                if (!geojson || !geojson.features || !geojson.features.length) return [];
                var props = geojson.features[0].properties;
                var fields = [];
                for (var k in props) fields.push(k);
                return fields.sort();
            }}

            function colorByField(table, field) {{
                if (!field) {{
                    layerColorField[table] = null;
                    layerColorMaps[table] = null;
                }} else {{
                    layerColorField[table] = field;
                    layerColorMaps[table] = buildColorMap(layerData[table], field);
                }}
                renderLayer(table);
            }}

            function updateLayerList() {{
                var html = '';
                for (var t in activeLayers) {{
                    var bc = layerBaseColor[t] || '#999';
                    var borderColor = layerColorField[t] ? '#667eea' : bc;
                    var fields = getFieldsForTable(t);

                    var fieldOpts = '<option value="">(single color)</option>';
                    fields.forEach(function(f) {{
                        var sel = (f === layerColorField[t]) ? ' selected' : '';
                        fieldOpts += '<option value="' + f + '"' + sel + '>' + f + '</option>';
                    }});

                    var uniqueCount = '';
                    if (layerColorField[t] && layerColorMaps[t]) {{
                        uniqueCount = '<span style="font-size:0.75em;color:#888;">(' + Object.keys(layerColorMaps[t]).length + ' values)</span>';
                    }}

                    html += '<div style="margin-bottom:10px;padding:8px;background:#f9f9f9;border-radius:6px;border-left:4px solid ' + borderColor + ';">' +
                            '<div style="display:flex;align-items:center;gap:6px;margin-bottom:6px;">' +
                            '<input type="checkbox" checked data-layer-toggle="' + t + '">' +
                            '<span style="flex:1;font-weight:600;font-size:0.9em;">' + t + '</span>' +
                            '<button data-layer-remove="' + t + '" style="width:auto;padding:2px 6px;margin:0;font-size:0.75em;">&#10005;</button>' +
                            '</div>' +
                            '<div style="padding:0 4px;">' +
                            '<label style="font-size:0.8em;color:#555;">Color by field:</label>' +
                            '<select style="width:100%;padding:4px;font-size:0.8em;margin:4px 0;" data-layer-colorby="' + t + '">' + fieldOpts + '</select>' +
                            uniqueCount +
                            '</div>' +
                            '<div style="padding:4px 4px 0;">' +
                            '<label style="font-size:0.75em;color:#888;">Opacity:</label>' +
                            '<input type="range" min="0" max="100" value="100" style="width:100%;cursor:pointer;" data-layer-opacity="' + t + '">' +
                            '</div>' +
                            '</div>';
                }}
                document.getElementById('layerList').innerHTML = html || '<p style="color:#999;font-size:0.85em;">No layers loaded</p>';

                // Wire up event listeners for layer controls
                document.querySelectorAll('[data-layer-toggle]').forEach(function(el) {{
                    el.addEventListener('change', function() {{
                        toggleLayer(this.getAttribute('data-layer-toggle'), this.checked);
                    }});
                }});
                document.querySelectorAll('[data-layer-remove]').forEach(function(el) {{
                    el.addEventListener('click', function() {{
                        removeLayer(this.getAttribute('data-layer-remove'));
                    }});
                }});
                document.querySelectorAll('[data-layer-colorby]').forEach(function(el) {{
                    el.addEventListener('change', function() {{
                        colorByField(this.getAttribute('data-layer-colorby'), this.value);
                    }});
                }});
                document.querySelectorAll('[data-layer-opacity]').forEach(function(el) {{
                    el.addEventListener('input', function() {{
                        setLayerOpacity(this.getAttribute('data-layer-opacity'), this.value);
                    }});
                }});
            }}

            function updateLegend() {{
                var html = '';
                for (var t in activeLayers) {{
                    var field = layerColorField[t];
                    if (field && layerColorMaps[t]) {{
                        html += '<div style="margin-bottom:10px;"><strong style="font-size:0.85em;">' + t + ' — ' + field + '</strong>';
                        var cm = layerColorMaps[t];
                        var keys = Object.keys(cm);
                        var maxShow = 20;
                        keys.slice(0, maxShow).forEach(function(v) {{
                            html += '<div class="layer-item"><span class="color-box" style="background:' + cm[v] + ';"></span><span style="font-size:0.8em;">' + v + '</span></div>';
                        }});
                        if (keys.length > maxShow) {{
                            html += '<div style="font-size:0.75em;color:#888;">...and ' + (keys.length - maxShow) + ' more</div>';
                        }}
                        html += '</div>';
                    }} else {{
                        var bc = layerBaseColor[t] || '#999';
                        html += '<div class="layer-item"><span class="color-box" style="background:' + bc + ';"></span>' + t + '</div>';
                    }}
                }}
                document.getElementById('colorLegend').innerHTML = html || '<p style="color:#999;font-size:0.85em;">Load layers to see colors</p>';
            }}

            function setLayerOpacity(table, value) {{
                var layer = activeLayers[table];
                if (layer && layer.eachLayer) {{
                    layer.eachLayer(function(l) {{
                        if (l.setStyle) l.setStyle({{ fillOpacity: value/100 * 0.3, opacity: value/100 }});
                        if (l.setOpacity) l.setOpacity(value / 100);
                    }});
                }}
            }}

            function toggleLayer(table, visible) {{
                if (visible) {{ map.addLayer(activeLayers[table]); }}
                else {{ map.removeLayer(activeLayers[table]); }}
            }}

            function removeLayer(table) {{
                map.removeLayer(activeLayers[table]);
                delete activeLayers[table];
                delete layerData[table];
                delete layerColorField[table];
                delete layerColorMaps[table];
                delete layerBaseColor[table];
                updateLayerList();
                updateLegend();
            }}

            // Feature 1: Preset loader
            function loadPreset(name) {{
                var colorField, colorMap;
                if (name === 'heritage_risk') {{
                    colorField = 'ba_risk_band';
                    colorMap = {{'Critical':'#d62728','High':'#ff7f0e','Elevated':'#ffd700','Moderate':'#2ca02c','Low':'#1f77b4'}};
                }} else if (name === 'gentrification') {{
                    colorField = 'GENTRIFICATION_PRESSURE';
                    colorMap = null;
                }} else if (name === 'construction_era') {{
                    colorField = 'CONSTRUCTION_DECADE';
                    colorMap = null;
                }} else if (name === 'zoning') {{
                    colorField = 'ZN_ZONE_CODE';
                    colorMap = null;
                }} else {{ return; }}

                var table = 'building_assessment';
                if (layerData[table]) {{
                    layerColorField[table] = colorField;
                    layerColorMaps[table] = colorMap || buildColorMap(layerData[table], colorField);
                    renderLayer(table);
                    var bounds = activeLayers[table].getBounds();
                    if (bounds && bounds.isValid()) map.fitBounds(bounds, {{padding:[50,50]}});
                    return;
                }}

                fetch('/api/map_geojson/building_assessment?limit=50000')
                    .then(function(r) {{ return r.json(); }})
                    .then(function(geojson) {{
                        if (geojson.error) {{ alert(geojson.error); return; }}
                        layerData[table] = geojson;
                        layerBaseColor[table] = '#4363d8';
                        layerColorField[table] = colorField;
                        layerColorMaps[table] = colorMap || buildColorMap(geojson, colorField);
                        renderLayer(table);
                        var bounds = activeLayers[table].getBounds();
                        if (bounds && bounds.isValid()) map.fitBounds(bounds, {{padding:[50,50]}});
                    }})
                    .catch(function(err) {{ alert('Error: ' + err.message); }});
            }}

            document.querySelectorAll('.preset-btn').forEach(function(btn) {{
                btn.addEventListener('click', function() {{
                    loadPreset(this.getAttribute('data-preset'));
                }});
            }});

            // Feature 3: Building Detail Panel
            var savedLayerListHTML = '';
            var selectedBuildingLayer = null;

            var labelMap = {{
                'id': 'ID', 'ba_street': 'Street', 'ba_civic_number': 'Civic #', 'ba_full_address': 'Address',
                'ADDRESS_FULL': 'Full Address', 'WARD_NAME': 'Ward', 'ba_neighbourhood': 'Neighbourhood',
                'ba_risk_band': 'Risk Level', 'ba_risk_score': 'Risk Score', 'ba_has_heritage': 'Heritage',
                'ba_condition_rating': 'Condition', 'ba_condition_issues': 'Issues', 'ba_is_neglected': 'Neglected',
                'ba_is_vacant': 'Vacant', 'HCD_CONTRIBUTING': 'HCD Contributing', 'GENTRIFICATION_PRESSURE': 'Gentrification',
                'ba_building_type': 'Building Type', 'ba_stories': 'Storeys', 'ba_facade_material': 'Facade Material',
                'CONSTRUCTION_DECADE': 'Built Decade', 'ARCHITECTURAL_STYLE': 'Arch. Style',
                'MORPHOLOGICAL_ZONE': 'Morpho. Zone', 'DWELLING_UNITS': 'Units', 'FSI': 'FSI',
                'LOT_COVERAGE_PCT': 'Lot Coverage %',
                'CVA_2024': 'Assessed Value (2024)', 'COMMERCIAL_RENT_MID_PSF': 'Comm. Rent $/psf',
                'PERMITS_COUNT': 'Permits', 'PERMITS_TOTAL_COST': 'Permit Cost',
                'AIRBNB_DENSITY_75M': 'Airbnb nearby', 'ba_business_category': 'Business',
                'TENURE_ESTIMATE': 'Tenure', 'ANNUAL_RES_INCOME': 'Annual Res. Income',
                'AVG_UNIT_SIZE_SQM': 'Avg Unit Size (m2)',
                'ZN_ZONE_CODE': 'Zoning', 'ZN_HEIGHT_M': 'Max Height (m)',
                'ba_setback_front': 'Front Setback', 'ba_setback_side': 'Side Setback',
                'ba_lot_area_sqm': 'Lot Area (m2)', 'ba_gfa_sqm': 'GFA (m2)',
                'COMPOUND_VULNERABILITY_LEVEL': 'Vulnerability Level',
                'HERITAGE_REGISTER_STATUS': 'Heritage Register', 'COMMERCIAL_RENT_TIER': 'Rent Tier',
                'VACANCY_STATUS': 'Vacancy Status', 'DWELLING_UNIT_CATEGORY': 'Unit Category'
            }};

            var riskBadgeColors = {{
                'Critical': '#d62728', 'High': '#ff7f0e', 'Elevated': '#ffd700',
                'Moderate': '#2ca02c', 'Low': '#1f77b4'
            }};

            function fmtDetailVal(col, val) {{
                if (val === undefined || val === null || val === '') return '';
                if (typeof val === 'number') {{
                    if (col === 'CVA_2024' || col === 'PERMITS_TOTAL_COST' || col === 'ANNUAL_RES_INCOME')
                        return '$' + val.toLocaleString(undefined, {{maximumFractionDigits:0}});
                    if (col === 'COMMERCIAL_RENT_MID_PSF')
                        return '$' + val.toLocaleString(undefined, {{minimumFractionDigits:2, maximumFractionDigits:2}}) + '/psf';
                    if (col === 'LOT_COVERAGE_PCT')
                        return val.toLocaleString(undefined, {{maximumFractionDigits:1}}) + '%';
                    if (col === 'ba_lot_area_sqm' || col === 'ba_gfa_sqm' || col === 'AVG_UNIT_SIZE_SQM')
                        return val.toLocaleString(undefined, {{maximumFractionDigits:1}}) + ' m\u00B2';
                    if (col === 'ZN_HEIGHT_M' || col === 'ba_setback_front' || col === 'ba_setback_side')
                        return val.toLocaleString(undefined, {{maximumFractionDigits:1}}) + ' m';
                    if (col === 'FSI')
                        return val.toLocaleString(undefined, {{maximumFractionDigits:2}});
                }}
                return String(val);
            }}

            function clearBuildingHighlight() {{
                if (selectedBuildingLayer) {{
                    var table = 'building_assessment';
                    if (activeLayers[table]) {{
                        activeLayers[table].eachLayer(function(l) {{
                            if (l === selectedBuildingLayer) {{
                                var feat = l.feature;
                                if (feat) {{
                                    var gt = feat.geometry ? feat.geometry.type : '';
                                    if (gt === 'Point' || gt === 'MultiPoint') {{
                                        l.setStyle({{color: '#fff', weight: 1.5}});
                                    }} else {{
                                        l.setStyle(styleForFeature(table, feat));
                                    }}
                                }}
                            }}
                        }});
                    }}
                    selectedBuildingLayer = null;
                }}
            }}

            function showBuildingDetail(data, clickedLayer) {{
                savedLayerListHTML = document.getElementById('layerList').innerHTML;

                // Highlight selected building
                clearBuildingHighlight();
                if (clickedLayer) {{
                    selectedBuildingLayer = clickedLayer;
                    clickedLayer.setStyle({{color: '#FFD700', weight: 4}});
                    if (clickedLayer.bringToFront) clickedLayer.bringToFront();
                }}

                var sections = {{
                    'Location': ['id','ba_street','ba_civic_number','ba_full_address','ADDRESS_FULL','ba_neighbourhood','WARD_NAME'],
                    'Risk & Heritage': ['ba_risk_band','ba_risk_score','ba_has_heritage','ba_condition_rating','ba_condition_issues','ba_is_neglected','ba_is_vacant','HCD_CONTRIBUTING','GENTRIFICATION_PRESSURE'],
                    'Physical': ['ba_building_type','ba_stories','ba_facade_material','CONSTRUCTION_DECADE','ARCHITECTURAL_STYLE','MORPHOLOGICAL_ZONE','DWELLING_UNITS','FSI','LOT_COVERAGE_PCT'],
                    'Economic': ['CVA_2024','COMMERCIAL_RENT_MID_PSF','PERMITS_COUNT','PERMITS_TOTAL_COST','AIRBNB_DENSITY_75M','ba_business_category','TENURE_ESTIMATE','ANNUAL_RES_INCOME','AVG_UNIT_SIZE_SQM'],
                    'Built Form': ['ZN_ZONE_CODE','ZN_HEIGHT_M','ba_setback_front','ba_setback_side','ba_lot_area_sqm','ba_gfa_sqm']
                }};
                var html = '<div style="padding:5px;">';
                html += '<button id="btnBackToLayers" style="margin-bottom:10px;font-size:0.85em;">&#8592; Back to Layers</button>';

                // Header with risk badge
                var riskBand = data.ba_risk_band || '';
                var badgeColor = riskBadgeColors[riskBand] || '#999';
                var riskBadge = riskBand ? ' <span style="display:inline-block;padding:2px 8px;border-radius:10px;font-size:0.7em;color:#fff;background:' + badgeColor + ';vertical-align:middle;">' + riskBand + '</span>' : '';
                html += '<h3 style="color:#667eea;margin-bottom:4px;">Building #' + (data.id || '') + riskBadge + '</h3>';
                html += '<div style="font-size:0.85em;font-weight:600;margin-bottom:8px;color:#333;">' + (data.ba_full_address || data.ba_street || '') + '</div>';

                for (var sectionName in sections) {{
                    html += '<div style="margin-top:10px;"><strong style="color:#764ba2;font-size:0.85em;">' + sectionName + '</strong>';
                    html += '<table style="width:100%;font-size:0.8em;border-collapse:collapse;margin-top:4px;">';
                    sections[sectionName].forEach(function(col) {{
                        var formatted = fmtDetailVal(col, data[col]);
                        if (formatted !== '') {{
                            var displayLabel = labelMap[col] || col;
                            html += '<tr><td style="padding:3px 6px;color:#666;border-bottom:1px solid #f0f0f0;white-space:nowrap;">' + displayLabel + '</td>';
                            html += '<td style="padding:3px 6px;border-bottom:1px solid #f0f0f0;font-weight:500;">' + formatted + '</td></tr>';
                        }}
                    }});
                    html += '</table></div>';
                }}
                html += '</div>';
                html += '<div id="nearbyDataSection" style="margin-top:10px;"><em style="color:#999;font-size:0.8em;">Loading nearby data...</em></div>';
                document.getElementById('layerList').innerHTML = html;
                document.getElementById('btnBackToLayers').addEventListener('click', function() {{
                    clearBuildingHighlight();
                    document.getElementById('layerList').innerHTML = savedLayerListHTML;
                    updateLayerList();
                }});
                // Fetch nearby data for this building
                if (data.id) {{
                    fetch('/api/nearby_data?building_id=' + data.id)
                        .then(function(r) {{ return r.json(); }})
                        .then(function(nd) {{
                            var sec = document.getElementById('nearbyDataSection');
                            if (!sec) return;
                            if (nd.error) {{ sec.innerHTML = ''; return; }}
                            var h = '<strong style="color:#764ba2;font-size:0.85em;">Nearby (150m)</strong>';
                            h += '<table style="width:100%;font-size:0.8em;border-collapse:collapse;margin-top:4px;">';
                            var nearby = nd.nearby || {{}};
                            var any = false;
                            for (var tbl in nearby) {{
                                any = true;
                                h += '<tr><td style="padding:3px 6px;color:#666;border-bottom:1px solid #f0f0f0;">' + tbl + '</td>';
                                h += '<td style="padding:3px 6px;border-bottom:1px solid #f0f0f0;font-weight:500;">' + nearby[tbl] + '</td></tr>';
                            }}
                            h += '</table>';
                            sec.innerHTML = any ? h : '';
                        }})
                        .catch(function() {{
                            var sec = document.getElementById('nearbyDataSection');
                            if (sec) sec.innerHTML = '';
                        }});
                }}
            }}

            // Feature 6: DA Census Choropleth
            var censusOverlayLayer = null;
            var censusVarMap = {{
                'Population': {{
                    'Total Population': 'COL2___Chi',
                    'Dwellings': 'COL5___Chi'
                }},
                'Age': {{
                    'Median Age': 'COL14___\\u00c2',
                    '% Youth 0-14': 'COL11___\\u00c2',
                    '% Working 15-64': 'COL12___\\u00c2',
                    '% Seniors 65+': 'COL13___\\u00c2'
                }},
                'Income': {{
                    'Median Individual Income': 'COL69___Re',
                    'Median HH Income': 'COL133___R',
                    'Median After-tax HH': 'COL135___R'
                }},
                'Housing': {{
                    'Total Households': 'COL56___M',
                    '1-Person HH': 'COL57___M',
                    'Owner HH': 'COL148___R',
                    'Renter HH': 'COL150___R',
                    'Shelter Cost %': 'COL157___R'
                }},
                'Language': {{
                    'English Only': 'COL191___C',
                    'Neither Official': 'COL193___C',
                    'Non-official Mother Tongue': 'COL200___L'
                }}
            }};

            document.getElementById('censusThemeSelect').addEventListener('change', function() {{
                var theme = this.value;
                var varSel = document.getElementById('censusVarSelect');
                varSel.innerHTML = '<option value="">Select variable...</option>';
                if (theme && censusVarMap[theme]) {{
                    for (var label in censusVarMap[theme]) {{
                        var opt = document.createElement('option');
                        opt.value = censusVarMap[theme][label];
                        opt.textContent = label;
                        varSel.appendChild(opt);
                    }}
                }}
            }});

            document.getElementById('btnShowOverlay').addEventListener('click', function() {{
                var variable = document.getElementById('censusVarSelect').value;
                if (!variable) {{ alert('Select a variable first'); return; }}
                var opacity = document.getElementById('censusOpacity').value / 100;
                if (censusOverlayLayer) {{
                    map.removeLayer(censusOverlayLayer);
                    censusOverlayLayer = null;
                }}
                fetch('/api/da_choropleth?variable=' + encodeURIComponent(variable))
                    .then(function(r) {{ return r.json(); }})
                    .then(function(geojson) {{
                        if (geojson.error) {{ alert(geojson.error); return; }}
                        censusOverlayLayer = L.geoJSON(geojson, {{
                            style: function(feature) {{
                                return {{
                                    fillColor: feature.properties.fill_color || '#ccc',
                                    fillOpacity: opacity,
                                    color: '#333',
                                    weight: 1.5,
                                    opacity: 0.8
                                }};
                            }},
                            onEachFeature: function(feature, lyr) {{
                                var p = feature.properties;
                                var html = '<div style="font-size:0.85em;"><strong>DA ' + (p.ADIDU || '') + '</strong><br>';
                                html += '<strong>' + (p.variable_name || '') + ':</strong> ' + (p.value !== undefined ? p.value : 'N/A') + '</div>';
                                lyr.bindPopup(html);
                            }}
                        }}).addTo(map);
                        var bounds = censusOverlayLayer.getBounds();
                        if (bounds && bounds.isValid()) map.fitBounds(bounds, {{padding:[50,50]}});
                    }})
                    .catch(function(err) {{ alert('Error: ' + err.message); }});
            }});

            document.getElementById('btnRemoveOverlay').addEventListener('click', function() {{
                if (censusOverlayLayer) {{
                    map.removeLayer(censusOverlayLayer);
                    censusOverlayLayer = null;
                }}
            }});

            document.getElementById('censusOpacity').addEventListener('input', function() {{
                if (censusOverlayLayer) {{
                    var opacity = this.value / 100;
                    censusOverlayLayer.eachLayer(function(l) {{
                        if (l.setStyle) l.setStyle({{fillOpacity: opacity}});
                    }});
                }}
            }});

            // Wire up Load Layer button
            document.getElementById('btnLoadLayer').addEventListener('click', function(evt) {{
                loadLayer(evt);
            }});

            // Coordinate display on mouse move
            map.on('mousemove', function(e) {{
                document.getElementById('coordDisplay').textContent =
                    'Lat: ' + e.latlng.lat.toFixed(5) + ', Lng: ' + e.latlng.lng.toFixed(5);
            }});

            // Zoom to Kensington Market
            document.getElementById('btnZoomKensington').addEventListener('click', function() {{
                map.fitBounds([[43.649, -79.408], [43.661, -79.393]], {{padding: [30, 30]}});
            }});

            // Drawing / Measure tools
            var drawnItems = new L.FeatureGroup();
            map.addLayer(drawnItems);
            var measureMode = null;

            function startMeasure(type) {{
                measureMode = type;
                var handler;
                if (type === 'distance') {{
                    handler = new L.Draw.Polyline(map, {{
                        shapeOptions: {{ color: '#667eea', weight: 3, dashArray: '8,6' }}
                    }});
                }} else if (type === 'area') {{
                    handler = new L.Draw.Polygon(map, {{
                        shapeOptions: {{ color: '#764ba2', weight: 2, fillOpacity: 0.15 }}
                    }});
                }}
                if (handler) handler.enable();
            }}

            map.on(L.Draw.Event.CREATED, function(e) {{
                var layer = e.layer;
                drawnItems.addLayer(layer);
                var resultDiv = document.getElementById('measureResult');
                var resultText = document.getElementById('measureText');

                if (e.layerType === 'polyline') {{
                    var latlngs = layer.getLatLngs();
                    var totalDist = 0;
                    for (var i = 1; i < latlngs.length; i++) {{
                        totalDist += latlngs[i-1].distanceTo(latlngs[i]);
                    }}
                    if (totalDist > 1000) {{
                        resultText.textContent = 'Distance: ' + (totalDist / 1000).toFixed(2) + ' km';
                    }} else {{
                        resultText.textContent = 'Distance: ' + totalDist.toFixed(1) + ' m';
                    }}
                    resultDiv.style.display = 'block';
                }} else if (e.layerType === 'polygon') {{
                    var latlngs = layer.getLatLngs()[0];
                    var area = 0;
                    for (var i = 0; i < latlngs.length; i++) {{
                        var j = (i + 1) % latlngs.length;
                        area += latlngs[i].lng * latlngs[j].lat;
                        area -= latlngs[j].lng * latlngs[i].lat;
                    }}
                    area = Math.abs(area) / 2;
                    // Convert degrees^2 to m^2 approximately at lat 43.65
                    var latFactor = 111320;
                    var lngFactor = 111320 * Math.cos(43.655 * Math.PI / 180);
                    var areaM2 = area * latFactor * lngFactor;
                    if (areaM2 > 10000) {{
                        resultText.textContent = 'Area: ' + (areaM2 / 10000).toFixed(2) + ' ha (' + areaM2.toFixed(0) + ' m\u00B2)';
                    }} else {{
                        resultText.textContent = 'Area: ' + areaM2.toFixed(1) + ' m\u00B2';
                    }}
                    resultDiv.style.display = 'block';
                }}
                measureMode = null;
            }});

            document.getElementById('btnMeasureDist').addEventListener('click', function() {{
                startMeasure('distance');
            }});
            document.getElementById('btnMeasureArea').addEventListener('click', function() {{
                startMeasure('area');
            }});
            document.getElementById('btnClearDraw').addEventListener('click', function() {{
                drawnItems.clearLayers();
                document.getElementById('measureResult').style.display = 'none';
            }});
            document.getElementById('closeMeasure').addEventListener('click', function() {{
                document.getElementById('measureResult').style.display = 'none';
            }});

            // Fullscreen toggle
            document.getElementById('btnFullscreen').addEventListener('click', function() {{
                var mapEl = document.getElementById('map');
                if (!document.fullscreenElement) {{
                    mapEl.requestFullscreen().then(function() {{
                        setTimeout(function() {{ map.invalidateSize(); }}, 200);
                    }});
                }} else {{
                    document.exitFullscreen().then(function() {{
                        setTimeout(function() {{ map.invalidateSize(); }}, 200);
                    }});
                }}
            }});

            // Address search within loaded building_assessment layer
            var searchTimeout = null;
            document.getElementById('addressSearch').addEventListener('input', function() {{
                var q = this.value.trim().toLowerCase();
                var resultsDiv = document.getElementById('searchResults');
                if (q.length < 2) {{ resultsDiv.style.display = 'none'; return; }}

                clearTimeout(searchTimeout);
                searchTimeout = setTimeout(function() {{
                    var geojson = layerData['building_assessment'];
                    if (!geojson || !geojson.features) {{
                        resultsDiv.innerHTML = '<div style="color:#999;padding:8px;">Load building_assessment layer first</div>';
                        resultsDiv.style.display = 'block';
                        return;
                    }}
                    var matches = [];
                    geojson.features.forEach(function(f) {{
                        var addr = (f.properties.ba_full_address || f.properties.ba_street || '').toLowerCase();
                        var civic = String(f.properties.ba_civic_number || '').toLowerCase();
                        if (addr.indexOf(q) >= 0 || civic.indexOf(q) >= 0) {{
                            matches.push(f);
                        }}
                    }});
                    if (matches.length === 0) {{
                        resultsDiv.innerHTML = '<div style="color:#999;">No matches</div>';
                    }} else {{
                        resultsDiv.innerHTML = '';
                        matches.slice(0, 15).forEach(function(f) {{
                            var div = document.createElement('div');
                            var label = (f.properties.ba_civic_number || '') + ' ' + (f.properties.ba_street || '');
                            if (f.properties.ba_risk_band) {{
                                label += ' [' + f.properties.ba_risk_band + ']';
                            }}
                            div.textContent = label;
                            div.setAttribute('data-search-id', f.properties.id || '');
                            div.addEventListener('click', function() {{
                                var id = this.getAttribute('data-search-id');
                                resultsDiv.style.display = 'none';
                                // Fly to feature
                                var coords = f.geometry.coordinates;
                                if (f.geometry.type === 'Point') {{
                                    map.flyTo([coords[1], coords[0]], 18);
                                }} else if (f.geometry.type === 'Polygon') {{
                                    var c = coords[0][0];
                                    map.flyTo([c[1], c[0]], 18);
                                }}
                                // Show detail
                                if (id) {{
                                    fetch('/api/building/' + id)
                                        .then(function(r) {{ return r.json(); }})
                                        .then(function(data) {{
                                            if (!data.error) showBuildingDetail(data, null);
                                        }});
                                }}
                            }});
                            resultsDiv.appendChild(div);
                        }});
                        if (matches.length > 15) {{
                            var more = document.createElement('div');
                            more.style.color = '#888';
                            more.style.fontStyle = 'italic';
                            more.textContent = '... and ' + (matches.length - 15) + ' more';
                            resultsDiv.appendChild(more);
                        }}
                    }}
                    resultsDiv.style.display = 'block';
                }}, 200);
            }});

            // Hide search results on click outside
            document.addEventListener('click', function(e) {{
                if (!e.target.closest('.search-box')) {{
                    document.getElementById('searchResults').style.display = 'none';
                }}
            }});

            // Feature stats update
            function updateFeatureStats() {{
                var html = '';
                var totalFeatures = 0;
                for (var t in layerData) {{
                    var count = layerData[t].features ? layerData[t].features.length : 0;
                    totalFeatures += count;
                    html += '<div style="display:flex;justify-content:space-between;padding:2px 0;">' +
                            '<span>' + t + '</span><strong>' + count.toLocaleString() + '</strong></div>';
                }}
                if (totalFeatures > 0) {{
                    html = '<div style="border-bottom:1px solid #eee;padding-bottom:4px;margin-bottom:4px;font-weight:600;">Total: ' + totalFeatures.toLocaleString() + ' features</div>' + html;
                }}
                document.getElementById('featureStats').innerHTML = html || '<p>No layers loaded</p>';
            }}

            // Patch renderLayer to update feature stats
            var origRenderLayer = renderLayer;
            renderLayer = function(table) {{
                origRenderLayer(table);
                updateFeatureStats();
            }};
            var origRemoveLayer = removeLayer;
            removeLayer = function(table) {{
                origRemoveLayer(table);
                updateFeatureStats();
            }};

            // Scale bar
            L.control.scale({{ imperial: false, position: 'bottomleft' }}).addTo(map);

            function saveMapState() {{
                var c = map.getCenter();
                var state = new URLSearchParams({{
                    lat: c.lat.toFixed(5), lng: c.lng.toFixed(5), z: map.getZoom(),
                    layers: Object.keys(activeLayers).join(','),
                    basemap: document.getElementById('basemapSelect').value
                }});
                history.replaceState(null, '', '#' + state.toString());
            }}

            function restoreMapState() {{
                var hash = window.location.hash.substring(1);
                if (!hash) return;
                var params = new URLSearchParams(hash);
                var lat = parseFloat(params.get('lat')), lng = parseFloat(params.get('lng')), z = parseInt(params.get('z'));
                if (!isNaN(lat) && !isNaN(lng) && !isNaN(z)) {{
                    map.setView([lat, lng], z);
                }}
                var bm = params.get('basemap');
                if (bm && basemaps[bm]) {{
                    switchBasemap(bm);
                    document.getElementById('basemapSelect').value = bm;
                }}
                var layers = (params.get('layers') || '').split(',').filter(Boolean);
                layers.forEach(function(t) {{
                    fetch('/api/map_geojson/' + t + '?limit=50000')
                        .then(function(r) {{ return r.json(); }})
                        .then(function(geojson) {{
                            if (!geojson.error) {{
                                layerData[t] = geojson;
                                layerBaseColor[t] = nextColor();
                                layerColorField[t] = null;
                                layerColorMaps[t] = null;
                                renderLayer(t);
                            }}
                        }});
                }});
            }}

            document.getElementById('btnExportPng').addEventListener('click', function() {{
                var btn = this;
                btn.textContent = 'Capturing...';
                btn.disabled = true;
                html2canvas(document.getElementById('map'), {{ useCORS: true, allowTaint: true }}).then(function(canvas) {{
                    canvas.toBlob(function(blob) {{
                        var a = document.createElement('a');
                        a.href = URL.createObjectURL(blob);
                        a.download = 'kensington_map_' + new Date().toISOString().slice(0,10) + '.png';
                        a.click();
                        URL.revokeObjectURL(a.href);
                        btn.textContent = 'Export PNG';
                        btn.disabled = false;
                    }});
                }}).catch(function() {{
                    btn.textContent = 'Export PNG';
                    btn.disabled = false;
                }});
            }});

            // ===== Heatmap =====
            var heatmapLayer = null;

            function ensureBuildingAssessment(callback) {{
                if (layerData['building_assessment']) {{
                    callback();
                    return;
                }}
                fetch('/api/map_geojson/building_assessment?limit=50000')
                    .then(function(r) {{ return r.json(); }})
                    .then(function(geojson) {{
                        if (geojson.error) {{ alert(geojson.error); return; }}
                        layerData['building_assessment'] = geojson;
                        layerBaseColor['building_assessment'] = '#4363d8';
                        layerColorField['building_assessment'] = null;
                        layerColorMaps['building_assessment'] = null;
                        renderLayer('building_assessment');
                        callback();
                    }})
                    .catch(function(err) {{ alert('Error loading buildings: ' + err.message); }});
            }}

            document.getElementById('btnShowHeatmap').addEventListener('click', function() {{
                var field = document.getElementById('heatmapField').value;
                if (!field) {{ alert('Select a metric first'); return; }}
                ensureBuildingAssessment(function() {{
                    var geojson = layerData['building_assessment'];
                    var rawVals = [];
                    geojson.features.forEach(function(f) {{
                        var v = f.properties[field];
                        if (field === 'ba_is_vacant') {{
                            rawVals.push(v === 'YES' ? 1 : 0);
                        }} else if (field === 'ba_condition_rating') {{
                            rawVals.push(v != null ? (5 - Number(v)) / 4 : null);
                        }} else {{
                            rawVals.push(v != null ? Number(v) : null);
                        }}
                    }});
                    var nums = rawVals.filter(function(v) {{ return v !== null && !isNaN(v); }});
                    if (nums.length === 0) {{ alert('No numeric data for this field'); return; }}
                    var mn = Math.min.apply(null, nums);
                    var mx = Math.max.apply(null, nums);
                    var rng = mx - mn || 1;
                    var points = [];
                    geojson.features.forEach(function(f, i) {{
                        var v = rawVals[i];
                        if (v === null || isNaN(v)) return;
                        var coords = f.geometry.coordinates;
                        var lat, lng;
                        if (f.geometry.type === 'Point') {{
                            lat = coords[1]; lng = coords[0];
                        }} else if (f.geometry.type === 'Polygon') {{
                            lat = coords[0][0][1]; lng = coords[0][0][0];
                        }} else {{ return; }}
                        var intensity = (field === 'ba_is_vacant' || field === 'ba_condition_rating')
                            ? v : (v - mn) / rng;
                        points.push([lat, lng, intensity]);
                    }});
                    if (heatmapLayer) map.removeLayer(heatmapLayer);
                    heatmapLayer = L.heatLayer(points, {{ radius: 25, blur: 20, maxZoom: 17 }}).addTo(map);
                }});
            }});

            document.getElementById('btnRemoveHeatmap').addEventListener('click', function() {{
                if (heatmapLayer) {{
                    map.removeLayer(heatmapLayer);
                    heatmapLayer = null;
                }}
            }});

            // ===== Buffer Analysis =====
            var bufferLayer = null;

            document.getElementById('bufferRadius').addEventListener('input', function() {{
                document.getElementById('bufferRadiusLabel').textContent = this.value + 'm';
            }});

            document.getElementById('btnRunBuffer').addEventListener('click', function() {{
                if (!selectedBuildingLayer || !selectedBuildingLayer.feature) {{
                    alert('Click a building first to select it');
                    return;
                }}
                var bid = selectedBuildingLayer.feature.properties.id;
                if (!bid) {{ alert('Selected building has no ID'); return; }}
                var radius = document.getElementById('bufferRadius').value;
                var btn = this;
                btn.disabled = true;
                btn.textContent = 'Analyzing...';
                fetch('/api/buffer_analysis?building_id=' + bid + '&radius_m=' + radius)
                    .then(function(r) {{ return r.json(); }})
                    .then(function(data) {{
                        if (data.error) {{ alert(data.error); btn.disabled = false; btn.textContent = 'Analyze Selected Building'; return; }}
                        if (bufferLayer) map.removeLayer(bufferLayer);
                        bufferLayer = L.geoJSON(data.buffer_geojson, {{
                            style: {{ color: '#667eea', weight: 2, fillColor: '#667eea', fillOpacity: 0.12, dashArray: '6,4' }}
                        }}).addTo(map);
                        map.fitBounds(bufferLayer.getBounds(), {{ padding: [40, 40] }});
                        var html = '<strong>' + (data.building_address || 'Building #' + bid) + '</strong><br>';
                        html += '<em>' + data.radius_m + 'm buffer</em><hr style="margin:4px 0;">';
                        var nearby = data.nearby || {{}};
                        var hasData = false;
                        for (var tbl in nearby) {{
                            hasData = true;
                            html += '<div style="display:flex;justify-content:space-between;padding:2px 0;"><span>' + tbl + '</span><strong>' + nearby[tbl] + '</strong></div>';
                        }}
                        if (!hasData) html += '<span style="color:#999;">No nearby features found</span>';
                        document.getElementById('bufferResults').innerHTML = html;
                        btn.disabled = false;
                        btn.textContent = 'Analyze Selected Building';
                    }})
                    .catch(function(err) {{
                        alert('Error: ' + err.message);
                        btn.disabled = false;
                        btn.textContent = 'Analyze Selected Building';
                    }});
            }});

            map.on('moveend', saveMapState);

            updateLayerList();
            updateLegend();
            restoreMapState();
        </script>
        <script>{get_theme_js()}</script>
    </body>
    </html>
    """
    return html

@app.route('/analytics')
def analytics():
    conn = get_db_connection()
    try:
        # All queries scoped to Kensington Market via building_assessment
        df_gentrify = pd.read_sql_query(
            "SELECT GENTRIFICATION_PRESSURE as pressure, COUNT(*) as count FROM building_assessment WHERE GENTRIFICATION_PRESSURE IS NOT NULL GROUP BY GENTRIFICATION_PRESSURE ORDER BY count DESC", conn)
        # Simplify gentrification labels
        if not df_gentrify.empty:
            df_gentrify['label'] = df_gentrify['pressure'].apply(lambda x: x.split(' — ')[0].split(' – ')[0].strip() if (' — ' in str(x) or ' – ' in str(x)) else str(x)[:30])

        df_decade = pd.read_sql_query(
            "SELECT CONSTRUCTION_DECADE as decade, COUNT(*) as count FROM building_assessment WHERE CONSTRUCTION_DECADE IS NOT NULL GROUP BY CONSTRUCTION_DECADE ORDER BY CONSTRUCTION_DECADE", conn)

        df_style = pd.read_sql_query(
            "SELECT ARCHITECTURAL_STYLE as style, COUNT(*) as count FROM building_assessment WHERE ARCHITECTURAL_STYLE IS NOT NULL GROUP BY ARCHITECTURAL_STYLE ORDER BY count DESC LIMIT 10", conn)
        if not df_style.empty:
            df_style['label'] = df_style['style'].apply(lambda x: x[:40] + '...' if len(x) > 40 else x)

        df_business = pd.read_sql_query(
            "SELECT ba_business_category as category, COUNT(*) as count FROM building_assessment WHERE ba_business_category IS NOT NULL GROUP BY ba_business_category ORDER BY count DESC", conn)

        df_cva_street = pd.read_sql_query(
            """SELECT ba_street, ROUND(AVG("CVA_2024")) as avg_cva, COUNT(*) as buildings
               FROM building_assessment WHERE "CVA_2024" IS NOT NULL AND ba_street IS NOT NULL
               GROUP BY ba_street HAVING buildings >= 5 ORDER BY avg_cva DESC LIMIT 12""", conn)

        df_rent = pd.read_sql_query(
            """SELECT ba_street, ROUND(AVG(COMMERCIAL_RENT_MID_PSF),1) as avg_rent, COUNT(*) as buildings
               FROM building_assessment WHERE COMMERCIAL_RENT_MID_PSF IS NOT NULL AND ba_street IS NOT NULL
               GROUP BY ba_street HAVING buildings >= 3 ORDER BY avg_rent DESC LIMIT 10""", conn)

        df_risk_street = pd.read_sql_query(
            """SELECT ba_street, ROUND(AVG(ba_risk_score),1) as avg_risk,
                      SUM(CASE WHEN ba_risk_band IN ('Critical','High') THEN 1 ELSE 0 END) as critical_high,
                      COUNT(*) as total
               FROM building_assessment WHERE ba_street IS NOT NULL AND ba_risk_score IS NOT NULL
               GROUP BY ba_street HAVING total >= 5 ORDER BY avg_risk DESC LIMIT 12""", conn)

        df_heritage_style = pd.read_sql_query(
            """SELECT ARCHITECTURAL_STYLE as style, COUNT(*) as count,
                      ROUND(AVG(ba_condition_rating),1) as avg_cond
               FROM building_assessment WHERE ba_has_heritage='YES' AND ARCHITECTURAL_STYLE IS NOT NULL
               GROUP BY ARCHITECTURAL_STYLE ORDER BY count DESC LIMIT 8""", conn)
        if not df_heritage_style.empty:
            df_heritage_style['label'] = df_heritage_style['style'].apply(lambda x: x[:35] + '...' if len(x) > 35 else x)
    finally:
        conn.close()

    # Chart 1: Gentrification Pressure (pie)
    fig_gentrify = go.Figure()
    if not df_gentrify.empty:
        gent_colors = {'High': '#d62728', 'Medium-High': '#ff7f0e', 'Medium': '#ffd700', 'Low-Medium': '#2ca02c', 'Low': '#1f77b4'}
        colors = [gent_colors.get(l, '#999') for l in df_gentrify['label']]
        fig_gentrify.add_trace(go.Pie(labels=df_gentrify['label'], values=df_gentrify['count'],
                                       marker=dict(colors=colors), textinfo='label+percent', textposition='auto',
                                       hovertemplate='<b>%{label}</b><br>%{value} buildings (%{percent})<extra></extra>'))
    fig_gentrify.update_layout(title='Gentrification Pressure', height=380, template='plotly_white',
                               margin=dict(t=50, b=20), showlegend=True, legend=dict(title='Level'))
    c_gentrify = fig_gentrify.to_html(include_plotlyjs='cdn', div_id="c-gentrify", full_html=False)

    # Chart 2: Construction Decade (bar)
    fig_decade = go.Figure()
    if not df_decade.empty:
        fig_decade.add_trace(go.Bar(x=df_decade['decade'].astype(str) + 's', y=df_decade['count'],
                                     marker=dict(color='#764ba2'),
                                     hovertemplate='<b>%{x}</b><br>%{y} buildings<extra></extra>'))
    fig_decade.update_layout(title='Construction Era', height=380, template='plotly_white',
                             showlegend=False, xaxis_title='Decade', yaxis_title='Buildings', margin=dict(t=50, b=40))
    c_decade = fig_decade.to_html(include_plotlyjs=False, div_id="c-decade", full_html=False)

    # Chart 3: Architectural Styles (horizontal bar)
    fig_style = go.Figure()
    if not df_style.empty:
        fig_style.add_trace(go.Bar(y=df_style['label'], x=df_style['count'], orientation='h',
                                    marker=dict(color='#667eea'),
                                    hovertemplate='<b>%{y}</b><br>%{x} buildings<extra></extra>'))
    fig_style.update_layout(title='Top Architectural Styles', height=400, template='plotly_white',
                            showlegend=False, xaxis_title='Buildings', margin=dict(t=50, b=40, l=250))
    c_style = fig_style.to_html(include_plotlyjs=False, div_id="c-style", full_html=False)

    # Chart 4: Business Categories (pie)
    fig_business = go.Figure()
    if not df_business.empty:
        fig_business.add_trace(go.Pie(labels=df_business['category'], values=df_business['count'],
                                       textinfo='label+percent', textposition='auto',
                                       hovertemplate='<b>%{label}</b><br>%{value} storefronts (%{percent})<extra></extra>'))
    fig_business.update_layout(title='Business Categories', height=400, template='plotly_white',
                               margin=dict(t=50, b=20), showlegend=True, legend=dict(title='Category'))
    c_business = fig_business.to_html(include_plotlyjs=False, div_id="c-business", full_html=False)

    # Chart 5: Avg Property Value by Street (bar)
    fig_cva = go.Figure()
    if not df_cva_street.empty:
        fig_cva.add_trace(go.Bar(y=df_cva_street['ba_street'], x=df_cva_street['avg_cva'], orientation='h',
                                  marker=dict(color='#2ca02c'),
                                  hovertemplate='<b>%{y}</b><br>Avg CVA: $%{x:,.0f}<extra></extra>'))
    fig_cva.update_layout(title='Avg Assessed Value by Street (CVA 2024)', height=400, template='plotly_white',
                          showlegend=False, xaxis_title='Average CVA ($)', margin=dict(t=50, b=40, l=120))
    c_cva = fig_cva.to_html(include_plotlyjs=False, div_id="c-cva", full_html=False)

    # Chart 6: Avg Commercial Rent by Street (bar)
    fig_rent = go.Figure()
    if not df_rent.empty:
        fig_rent.add_trace(go.Bar(y=df_rent['ba_street'], x=df_rent['avg_rent'], orientation='h',
                                   marker=dict(color='#ff7f0e'),
                                   hovertemplate='<b>%{y}</b><br>Avg Rent: $%{x:.1f}/psf<extra></extra>'))
    fig_rent.update_layout(title='Avg Commercial Rent by Street ($/psf)', height=380, template='plotly_white',
                           showlegend=False, xaxis_title='$/psf', margin=dict(t=50, b=40, l=120))
    c_rent = fig_rent.to_html(include_plotlyjs=False, div_id="c-rent", full_html=False)

    # Chart 7: Risk Score by Street (bar with critical/high count)
    fig_risk_st = go.Figure()
    if not df_risk_street.empty:
        fig_risk_st.add_trace(go.Bar(y=df_risk_street['ba_street'], x=df_risk_street['avg_risk'], orientation='h',
                                      name='Avg Risk Score', marker=dict(color='#d62728'),
                                      hovertemplate='<b>%{y}</b><br>Avg Risk: %{x}<extra></extra>'))
    fig_risk_st.update_layout(title='Avg Risk Score by Street (highest first)', height=400, template='plotly_white',
                              showlegend=False, xaxis_title='Avg Risk Score', margin=dict(t=50, b=40, l=120))
    c_risk_st = fig_risk_st.to_html(include_plotlyjs=False, div_id="c-risk-st", full_html=False)

    # Chart 8: Heritage by Style with avg condition (grouped)
    fig_her_style = go.Figure()
    if not df_heritage_style.empty:
        fig_her_style.add_trace(go.Bar(y=df_heritage_style['label'], x=df_heritage_style['count'], orientation='h',
                                        name='Count', marker=dict(color='#667eea'),
                                        hovertemplate='<b>%{y}</b><br>%{x} buildings<extra></extra>'))
    fig_her_style.update_layout(title='Heritage Buildings by Architectural Style', height=400, template='plotly_white',
                                showlegend=False, xaxis_title='Buildings', margin=dict(t=50, b=40, l=250))
    c_her_style = fig_her_style.to_html(include_plotlyjs=False, div_id="c-her-style", full_html=False)

    # --- Additional analytics queries ---
    conn2 = get_db_connection()
    try:
        df_stories = pd.read_sql_query(
            "SELECT ba_stories as stories, COUNT(*) as count FROM building_assessment WHERE ba_stories IS NOT NULL AND ba_stories > 0 GROUP BY ba_stories ORDER BY ba_stories", conn2)

        df_morph = pd.read_sql_query(
            "SELECT MORPHOLOGICAL_ZONE as zone, COUNT(*) as count FROM building_assessment WHERE MORPHOLOGICAL_ZONE IS NOT NULL GROUP BY MORPHOLOGICAL_ZONE ORDER BY count DESC", conn2)
        if not df_morph.empty:
            df_morph['label'] = df_morph['zone'].apply(lambda x: x.split(' — ')[0].split(' – ')[0].strip() if (' — ' in str(x) or ' – ' in str(x)) else str(x)[:35])

        df_tenure = pd.read_sql_query(
            "SELECT TENURE_ESTIMATE as tenure, COUNT(*) as count FROM building_assessment WHERE TENURE_ESTIMATE IS NOT NULL GROUP BY TENURE_ESTIMATE ORDER BY count DESC", conn2)
        if not df_tenure.empty:
            df_tenure['label'] = df_tenure['tenure'].apply(lambda x: x[:40] + '...' if len(x) > 40 else x)

        df_neglect = pd.read_sql_query(
            """SELECT ba_street, SUM(CASE WHEN ba_is_neglected='YES' THEN 1 ELSE 0 END) as neglected,
                      COUNT(*) as total,
                      ROUND(SUM(CASE WHEN ba_is_neglected='YES' THEN 1.0 ELSE 0 END)/COUNT(*)*100, 1) as pct
               FROM building_assessment WHERE ba_street IS NOT NULL
               GROUP BY ba_street HAVING neglected > 0 ORDER BY pct DESC LIMIT 12""", conn2)

        df_airbnb = pd.read_sql_query(
            """SELECT ba_street, ROUND(AVG(AIRBNB_DENSITY_75M),1) as avg_density, MAX(AIRBNB_DENSITY_75M) as max_density
               FROM building_assessment WHERE AIRBNB_DENSITY_75M IS NOT NULL AND ba_street IS NOT NULL
               GROUP BY ba_street HAVING COUNT(*) >= 5 ORDER BY avg_density DESC LIMIT 10""", conn2)

        df_permits_st = pd.read_sql_query(
            """SELECT ba_street, SUM(PERMITS_COUNT) as permits, ROUND(SUM(PERMITS_TOTAL_COST)/1000000,1) as cost_m
               FROM building_assessment WHERE PERMITS_COUNT IS NOT NULL AND ba_street IS NOT NULL
               GROUP BY ba_street ORDER BY cost_m DESC LIMIT 10""", conn2)

        df_density_built = pd.read_sql_query(
            """SELECT ba_street, ROUND(AVG(FSI),2) as avg_fsi, ROUND(AVG(LOT_COVERAGE_PCT),1) as avg_lot_cov
               FROM building_assessment WHERE FSI IS NOT NULL AND ba_street IS NOT NULL
               GROUP BY ba_street HAVING COUNT(*) >= 5 ORDER BY avg_fsi DESC LIMIT 10""", conn2)

        df_units_street = pd.read_sql_query(
            """SELECT ba_street, SUM(DWELLING_UNITS) as units, COUNT(*) as buildings,
                      ROUND(AVG(DWELLING_UNITS),1) as avg_units
               FROM building_assessment WHERE DWELLING_UNITS IS NOT NULL AND ba_street IS NOT NULL
               GROUP BY ba_street ORDER BY units DESC LIMIT 10""", conn2)

        df_issues = pd.read_sql_query(
            """SELECT ba_condition_issues as issue, COUNT(*) as count
               FROM building_assessment WHERE ba_condition_issues IS NOT NULL
               GROUP BY ba_condition_issues ORDER BY count DESC LIMIT 10""", conn2)
        if not df_issues.empty:
            df_issues['label'] = df_issues['issue'].apply(lambda x: x[:35] + '...' if len(x) > 35 else x)

        df_zoning = pd.read_sql_query(
            "SELECT ZN_ZONE_CODE as zone, COUNT(*) as count FROM building_assessment WHERE ZN_ZONE_CODE IS NOT NULL GROUP BY ZN_ZONE_CODE ORDER BY count DESC", conn2)
    finally:
        conn2.close()

    # Chart 9: Building Heights (stories)
    fig_stories = go.Figure()
    if not df_stories.empty:
        fig_stories.add_trace(go.Bar(x=df_stories['stories'].astype(str), y=df_stories['count'],
                                      marker=dict(color='#667eea'),
                                      hovertemplate='%{x} storeys<br>%{y} buildings<extra></extra>'))
    fig_stories.update_layout(title='Building Heights (Storeys)', height=350, template='plotly_white',
                              showlegend=False, xaxis_title='Storeys', yaxis_title='Buildings', margin=dict(t=50, b=40))
    c_stories = fig_stories.to_html(include_plotlyjs=False, div_id="c-stories", full_html=False)

    # Chart 10: Morphological Zones (pie)
    fig_morph = go.Figure()
    if not df_morph.empty:
        fig_morph.add_trace(go.Pie(labels=df_morph['label'], values=df_morph['count'],
                                    textinfo='label+percent', textposition='auto',
                                    hovertemplate='<b>%{label}</b><br>%{value} buildings (%{percent})<extra></extra>'))
    fig_morph.update_layout(title='Morphological Zones', height=380, template='plotly_white',
                            margin=dict(t=50, b=20), showlegend=True, legend=dict(title='Zone', font=dict(size=10)))
    c_morph = fig_morph.to_html(include_plotlyjs=False, div_id="c-morph", full_html=False)

    # Chart 11: Tenure Estimate (pie)
    fig_tenure = go.Figure()
    if not df_tenure.empty:
        fig_tenure.add_trace(go.Pie(labels=df_tenure['label'], values=df_tenure['count'],
                                     marker=dict(colors=['#667eea','#764ba2','#f58231','#42d4f4','#2ca02c']),
                                     textinfo='label+percent', textposition='auto',
                                     hovertemplate='<b>%{label}</b><br>%{value} buildings (%{percent})<extra></extra>'))
    fig_tenure.update_layout(title='Tenure Estimate', height=380, template='plotly_white',
                             margin=dict(t=50, b=20), showlegend=True, legend=dict(title='Tenure'))
    c_tenure = fig_tenure.to_html(include_plotlyjs=False, div_id="c-tenure", full_html=False)

    # Chart 12: Neglect Rate by Street
    fig_neglect = go.Figure()
    if not df_neglect.empty:
        fig_neglect.add_trace(go.Bar(y=df_neglect['ba_street'], x=df_neglect['pct'], orientation='h',
                                      marker=dict(color='#d62728'),
                                      hovertemplate='<b>%{y}</b><br>%{x}% neglected (%{customdata[0]} of %{customdata[1]})<extra></extra>',
                                      customdata=list(zip(df_neglect['neglected'], df_neglect['total']))))
    fig_neglect.update_layout(title='Neglect Rate by Street (%)', height=400, template='plotly_white',
                              showlegend=False, xaxis_title='% Neglected', margin=dict(t=50, b=40, l=120))
    c_neglect = fig_neglect.to_html(include_plotlyjs=False, div_id="c-neglect", full_html=False)

    # Chart 13: Airbnb Density by Street
    fig_airbnb = go.Figure()
    if not df_airbnb.empty:
        fig_airbnb.add_trace(go.Bar(y=df_airbnb['ba_street'], x=df_airbnb['avg_density'], orientation='h',
                                     name='Avg within 75m', marker=dict(color='#ff7f0e'),
                                     hovertemplate='<b>%{y}</b><br>Avg Airbnb within 75m: %{x}<extra></extra>'))
    fig_airbnb.update_layout(title='Airbnb Density by Street (avg listings within 75m)', height=380, template='plotly_white',
                             showlegend=False, xaxis_title='Avg Airbnb Listings', margin=dict(t=50, b=40, l=120))
    c_airbnb = fig_airbnb.to_html(include_plotlyjs=False, div_id="c-airbnb", full_html=False)

    # Chart 14: Building Permits by Street (cost)
    fig_permits = go.Figure()
    if not df_permits_st.empty:
        fig_permits.add_trace(go.Bar(y=df_permits_st['ba_street'], x=df_permits_st['cost_m'], orientation='h',
                                      marker=dict(color='#2ca02c'),
                                      hovertemplate='<b>%{y}</b><br>$%{x}M in permits (%{customdata} permits)<extra></extra>',
                                      customdata=df_permits_st['permits']))
    fig_permits.update_layout(title='Building Permit Investment by Street ($M)', height=380, template='plotly_white',
                              showlegend=False, xaxis_title='Total Cost ($M)', margin=dict(t=50, b=40, l=120))
    c_permits = fig_permits.to_html(include_plotlyjs=False, div_id="c-permits", full_html=False)

    # Chart 15: Built Density (FSI by street)
    fig_fsi = go.Figure()
    if not df_density_built.empty:
        fig_fsi.add_trace(go.Bar(y=df_density_built['ba_street'], x=df_density_built['avg_fsi'], orientation='h',
                                  name='Avg FSI', marker=dict(color='#764ba2'),
                                  hovertemplate='<b>%{y}</b><br>Avg FSI: %{x}<br>Avg Lot Coverage: %{customdata}%<extra></extra>',
                                  customdata=df_density_built['avg_lot_cov']))
    fig_fsi.update_layout(title='Built Density by Street (Avg FSI)', height=380, template='plotly_white',
                          showlegend=False, xaxis_title='Floor Space Index', margin=dict(t=50, b=40, l=120))
    c_fsi = fig_fsi.to_html(include_plotlyjs=False, div_id="c-fsi", full_html=False)

    # Chart 16: Dwelling Units by Street
    fig_units = go.Figure()
    if not df_units_street.empty:
        fig_units.add_trace(go.Bar(y=df_units_street['ba_street'], x=df_units_street['units'], orientation='h',
                                    marker=dict(color='#42d4f4'),
                                    hovertemplate='<b>%{y}</b><br>%{x} units (%{customdata[0]} bldgs, avg %{customdata[1]}/bldg)<extra></extra>',
                                    customdata=list(zip(df_units_street['buildings'], df_units_street['avg_units']))))
    fig_units.update_layout(title='Dwelling Units by Street', height=380, template='plotly_white',
                            showlegend=False, xaxis_title='Total Dwelling Units', margin=dict(t=50, b=40, l=120))
    c_units = fig_units.to_html(include_plotlyjs=False, div_id="c-units", full_html=False)

    # Chart 17: Condition Issues (bar)
    fig_issues = go.Figure()
    if not df_issues.empty:
        fig_issues.add_trace(go.Bar(y=df_issues['label'], x=df_issues['count'], orientation='h',
                                     marker=dict(color='#d62728'),
                                     hovertemplate='<b>%{y}</b><br>%{x} buildings<extra></extra>'))
    fig_issues.update_layout(title='Most Common Condition Issues', height=380, template='plotly_white',
                             showlegend=False, xaxis_title='Buildings', margin=dict(t=50, b=40, l=250))
    c_issues = fig_issues.to_html(include_plotlyjs=False, div_id="c-issues", full_html=False)

    # Chart 18: Zoning (donut)
    fig_zoning = go.Figure()
    if not df_zoning.empty:
        zone_labels = {'R': 'Residential (R)', 'CR': 'Commercial-Residential (CR)', 'OR': 'Open Space Rec (OR)', 'O': 'Open Space (O)'}
        fig_zoning.add_trace(go.Pie(labels=[zone_labels.get(z, z) for z in df_zoning['zone']], values=df_zoning['count'],
                                     hole=0.4, marker=dict(colors=['#667eea','#ff7f0e','#2ca02c','#42d4f4']),
                                     textinfo='label+percent', textposition='auto',
                                     hovertemplate='<b>%{label}</b><br>%{value} buildings (%{percent})<extra></extra>'))
    fig_zoning.update_layout(title='Zoning Distribution', height=380, template='plotly_white',
                             margin=dict(t=50, b=20), showlegend=True, legend=dict(title='Zone'))
    c_zoning = fig_zoning.to_html(include_plotlyjs=False, div_id="c-zoning", full_html=False)

    # ===== Census Dissemination Area Analytics =====
    conn3 = get_db_connection()
    try:
        df_da = pd.read_sql_query("""
            SELECT ADIDU,
                COL2___Chi as pop, COL5___Chi as dwellings, COL6___Chi as occ_dwellings,
                COL8___Chi as area_sqm,
                [COL11___Â] as pct_0_14, [COL12___Â] as pct_15_64, [COL13___Â] as pct_65plus,
                [COL14___Â] as median_age,
                COL15___Ca as families, COL30___Ca as avg_fam_size,
                COL56___M as total_hh, COL57___M as hh_1person, COL58___M as hh_couple,
                COL69___Re as median_income_ind, COL71___Re as median_after_tax_ind,
                COL133___R as median_income_hh, COL135___R as median_after_tax_hh,
                COL147___R as hh_tenure_total, COL148___R as hh_owner, COL150___R as hh_renter,
                COL157___R as shelter_cost_pct,
                COL190___C as lang_total, COL191___C as lang_english, COL193___C as lang_neither, COL194___C as lang_both,
                COL195___L as mt_total, COL196___L as mt_responses, COL197___L as mt_english,
                COL198___L as mt_french, COL199___L as mt_nonoff_single, COL200___L as mt_other
            FROM aires_de_diffusion_kensington_chinatown_mtm10
            ORDER BY ADIDU
        """, conn3)
    finally:
        conn3.close()

    da_labels = ['DA ' + d[-3:] for d in df_da['ADIDU']]
    da_colors = ['#667eea', '#764ba2', '#ff7f0e', '#2ca02c', '#d62728', '#42d4f4', '#f58231']

    # Chart 19: Population by DA
    fig_da_pop = go.Figure()
    fig_da_pop.add_trace(go.Bar(x=da_labels, y=df_da['pop'], marker=dict(color=da_colors),
                                 hovertemplate='<b>%{x}</b><br>Population: %{y:,.0f}<extra></extra>'))
    fig_da_pop.update_layout(title='Population by Dissemination Area (2021 Census)', height=380,
                              template='plotly_white', showlegend=False, yaxis_title='Population', margin=dict(t=50, b=40))
    c_da_pop = fig_da_pop.to_html(include_plotlyjs=False, div_id="c-da-pop", full_html=False)

    # Chart 20: Age Distribution by DA (stacked bar)
    fig_da_age = go.Figure()
    fig_da_age.add_trace(go.Bar(x=da_labels, y=df_da['pct_0_14'], name='0-14 yrs', marker=dict(color='#42d4f4'),
                                 hovertemplate='<b>%{x}</b><br>0-14: %{y:.1f}%<extra></extra>'))
    fig_da_age.add_trace(go.Bar(x=da_labels, y=df_da['pct_15_64'], name='15-64 yrs', marker=dict(color='#667eea'),
                                 hovertemplate='<b>%{x}</b><br>15-64: %{y:.1f}%<extra></extra>'))
    fig_da_age.add_trace(go.Bar(x=da_labels, y=df_da['pct_65plus'], name='65+ yrs', marker=dict(color='#d62728'),
                                 hovertemplate='<b>%{x}</b><br>65+: %{y:.1f}%<extra></extra>'))
    fig_da_age.update_layout(title='Age Distribution by DA (%)', height=380, template='plotly_white',
                              barmode='stack', yaxis_title='% of Population', margin=dict(t=50, b=40),
                              legend=dict(title='Age Group'))
    c_da_age = fig_da_age.to_html(include_plotlyjs=False, div_id="c-da-age", full_html=False)

    # Chart 21: Median Age by DA
    fig_da_medage = go.Figure()
    avg_age = df_da['median_age'].mean()
    fig_da_medage.add_trace(go.Bar(x=da_labels, y=df_da['median_age'], marker=dict(color=da_colors),
                                    hovertemplate='<b>%{x}</b><br>Median Age: %{y:.1f}<extra></extra>'))
    fig_da_medage.add_hline(y=avg_age, line_dash="dash", line_color="#d62728",
                             annotation_text=f"Avg: {avg_age:.1f}")
    fig_da_medage.update_layout(title='Median Age by DA', height=380, template='plotly_white',
                                 showlegend=False, yaxis_title='Median Age', margin=dict(t=50, b=40))
    c_da_medage = fig_da_medage.to_html(include_plotlyjs=False, div_id="c-da-medage", full_html=False)

    # Chart 22: Median Income Comparison (individual vs household)
    fig_da_income = go.Figure()
    fig_da_income.add_trace(go.Bar(x=da_labels, y=df_da['median_income_ind'], name='Individual',
                                    marker=dict(color='#667eea'),
                                    hovertemplate='<b>%{x}</b><br>Individual: $%{y:,.0f}<extra></extra>'))
    fig_da_income.add_trace(go.Bar(x=da_labels, y=df_da['median_income_hh'], name='Household',
                                    marker=dict(color='#2ca02c'),
                                    hovertemplate='<b>%{x}</b><br>Household: $%{y:,.0f}<extra></extra>'))
    fig_da_income.update_layout(title='Median Income: Individual vs Household by DA', height=380,
                                 template='plotly_white', barmode='group', yaxis_title='Median Income ($)',
                                 margin=dict(t=50, b=40), legend=dict(title='Type'))
    c_da_income = fig_da_income.to_html(include_plotlyjs=False, div_id="c-da-income", full_html=False)

    # Chart 23: Housing Tenure (Owner vs Renter by DA)
    fig_da_tenure = go.Figure()
    fig_da_tenure.add_trace(go.Bar(x=da_labels, y=df_da['hh_owner'], name='Owner',
                                    marker=dict(color='#2ca02c'),
                                    hovertemplate='<b>%{x}</b><br>Owner: %{y:,.0f}<extra></extra>'))
    fig_da_tenure.add_trace(go.Bar(x=da_labels, y=df_da['hh_renter'], name='Renter',
                                    marker=dict(color='#ff7f0e'),
                                    hovertemplate='<b>%{x}</b><br>Renter: %{y:,.0f}<extra></extra>'))
    fig_da_tenure.update_layout(title='Housing Tenure by DA (Owner vs Renter)', height=380,
                                 template='plotly_white', barmode='stack', yaxis_title='Households',
                                 margin=dict(t=50, b=40), legend=dict(title='Tenure'))
    c_da_tenure = fig_da_tenure.to_html(include_plotlyjs=False, div_id="c-da-tenure", full_html=False)

    # Chart 24: Shelter Cost as % of Income
    fig_da_shelter = go.Figure()
    colors_shelter = ['#2ca02c' if v < 25 else '#ff7f0e' if v < 30 else '#d62728' for v in df_da['shelter_cost_pct']]
    fig_da_shelter.add_trace(go.Bar(x=da_labels, y=df_da['shelter_cost_pct'],
                                     marker=dict(color=colors_shelter),
                                     hovertemplate='<b>%{x}</b><br>Shelter: %{y:.1f}% of income<extra></extra>'))
    fig_da_shelter.add_hline(y=30, line_dash="dash", line_color="#d62728",
                              annotation_text="Affordability threshold (30%)")
    fig_da_shelter.update_layout(title='Shelter Cost as % of Income by DA', height=380, template='plotly_white',
                                  showlegend=False, yaxis_title='% of Income', margin=dict(t=50, b=40))
    c_da_shelter = fig_da_shelter.to_html(include_plotlyjs=False, div_id="c-da-shelter", full_html=False)

    # Chart 25: Household Composition (1-person vs couple vs other)
    fig_da_hhtype = go.Figure()
    hh_other = df_da['total_hh'] - df_da['hh_1person'] - df_da['hh_couple']
    fig_da_hhtype.add_trace(go.Bar(x=da_labels, y=df_da['hh_1person'], name='1-person',
                                    marker=dict(color='#667eea'),
                                    hovertemplate='<b>%{x}</b><br>1-person: %{y:,.0f}<extra></extra>'))
    fig_da_hhtype.add_trace(go.Bar(x=da_labels, y=df_da['hh_couple'], name='Couple',
                                    marker=dict(color='#2ca02c'),
                                    hovertemplate='<b>%{x}</b><br>Couple: %{y:,.0f}<extra></extra>'))
    fig_da_hhtype.add_trace(go.Bar(x=da_labels, y=hh_other, name='Other/Family',
                                    marker=dict(color='#ff7f0e'),
                                    hovertemplate='<b>%{x}</b><br>Other: %{y:,.0f}<extra></extra>'))
    fig_da_hhtype.update_layout(title='Household Composition by DA', height=380, template='plotly_white',
                                 barmode='stack', yaxis_title='Households', margin=dict(t=50, b=40),
                                 legend=dict(title='Type'))
    c_da_hhtype = fig_da_hhtype.to_html(include_plotlyjs=False, div_id="c-da-hhtype", full_html=False)

    # Chart 26: Population Density by DA (moved here, was chart 28)
    # Charts 27-28 moved to diversity tab

    # Chart 28: Population Density by DA
    fig_da_density = go.Figure()
    density = df_da['pop'] / (df_da['area_sqm'] / 10000)  # per hectare
    fig_da_density.add_trace(go.Bar(x=da_labels, y=density, marker=dict(color=da_colors),
                                     hovertemplate='<b>%{x}</b><br>Density: %{y:,.0f} people/ha<extra></extra>'))
    fig_da_density.update_layout(title='Population Density by DA (people/hectare)', height=380,
                                  template='plotly_white', showlegend=False, yaxis_title='People per hectare',
                                  margin=dict(t=50, b=40))
    c_da_density = fig_da_density.to_html(include_plotlyjs=False, div_id="c-da-density", full_html=False)

    # ===== Diversity & Language Charts (from same DA table) =====

    # D1: Knowledge of Official Languages by DA (stacked bar)
    fig_da_lang = go.Figure()
    fig_da_lang.add_trace(go.Bar(x=da_labels, y=df_da['lang_english'], name='English only',
                                  marker=dict(color='#667eea'),
                                  hovertemplate='<b>%{x}</b><br>English only: %{y:,.0f}<extra></extra>'))
    fig_da_lang.add_trace(go.Bar(x=da_labels, y=df_da['lang_both'], name='English + French',
                                  marker=dict(color='#2ca02c'),
                                  hovertemplate='<b>%{x}</b><br>Both: %{y:,.0f}<extra></extra>'))
    fig_da_lang.add_trace(go.Bar(x=da_labels, y=df_da['lang_neither'], name='Neither official lang.',
                                  marker=dict(color='#d62728'),
                                  hovertemplate='<b>%{x}</b><br>Neither: %{y:,.0f}<extra></extra>'))
    fig_da_lang.update_layout(title='Knowledge of Official Languages by DA', height=380, template='plotly_white',
                               barmode='stack', yaxis_title='People', margin=dict(t=50, b=40),
                               legend=dict(title='Language'))
    c_da_lang = fig_da_lang.to_html(include_plotlyjs=False, div_id="c-da-lang", full_html=False)

    # D2: Mother Tongue by DA (stacked bar)
    fig_da_mt = go.Figure()
    fig_da_mt.add_trace(go.Bar(x=da_labels, y=df_da['mt_english'], name='English',
                                marker=dict(color='#667eea'),
                                hovertemplate='<b>%{x}</b><br>English: %{y:,.0f}<extra></extra>'))
    fig_da_mt.add_trace(go.Bar(x=da_labels, y=df_da['mt_french'], name='French',
                                marker=dict(color='#764ba2'),
                                hovertemplate='<b>%{x}</b><br>French: %{y:,.0f}<extra></extra>'))
    fig_da_mt.add_trace(go.Bar(x=da_labels, y=df_da['mt_other'], name='Non-official',
                                marker=dict(color='#ff7f0e'),
                                hovertemplate='<b>%{x}</b><br>Non-official: %{y:,.0f}<extra></extra>'))
    fig_da_mt.update_layout(title='Mother Tongue by DA', height=380, template='plotly_white',
                             barmode='stack', yaxis_title='People', margin=dict(t=50, b=40),
                             legend=dict(title='Language'))
    c_da_mt = fig_da_mt.to_html(include_plotlyjs=False, div_id="c-da-mt", full_html=False)

    # D3: Non-official Mother Tongue % by DA (linguistic diversity indicator)
    fig_da_nonoff = go.Figure()
    nonoff_pct = (df_da['mt_other'] / df_da['mt_total'] * 100).round(1)
    colors_nonoff = ['#d62728' if v > 60 else '#ff7f0e' if v > 40 else '#2ca02c' for v in nonoff_pct]
    fig_da_nonoff.add_trace(go.Bar(x=da_labels, y=nonoff_pct,
                                    marker=dict(color=colors_nonoff),
                                    hovertemplate='<b>%{x}</b><br>Non-official mother tongue: %{y:.1f}%<extra></extra>'))
    avg_nonoff = nonoff_pct.mean()
    fig_da_nonoff.add_hline(y=avg_nonoff, line_dash="dash", line_color="#764ba2",
                             annotation_text=f"Avg: {avg_nonoff:.1f}%")
    fig_da_nonoff.update_layout(title='Non-Official Mother Tongue (% of population by DA)', height=380,
                                 template='plotly_white', showlegend=False,
                                 yaxis_title='% Non-official Mother Tongue', margin=dict(t=50, b=40))
    c_da_nonoff = fig_da_nonoff.to_html(include_plotlyjs=False, div_id="c-da-nonoff", full_html=False)

    # D4: Linguistic Isolation Risk — % speaking neither English nor French
    fig_da_isolate = go.Figure()
    isolate_pct = (df_da['lang_neither'] / df_da['lang_total'] * 100).round(1)
    colors_iso = ['#d62728' if v > 15 else '#ff7f0e' if v > 10 else '#2ca02c' for v in isolate_pct]
    fig_da_isolate.add_trace(go.Bar(x=da_labels, y=isolate_pct,
                                     marker=dict(color=colors_iso),
                                     hovertemplate='<b>%{x}</b><br>Neither official: %{y:.1f}% (%{customdata:,.0f} people)<extra></extra>',
                                     customdata=df_da['lang_neither']))
    fig_da_isolate.update_layout(title='Linguistic Isolation (% speaking neither English nor French)', height=380,
                                  template='plotly_white', showlegend=False,
                                  yaxis_title='% of Population', margin=dict(t=50, b=40))
    c_da_isolate = fig_da_isolate.to_html(include_plotlyjs=False, div_id="c-da-isolate", full_html=False)

    # D5: Aggregated Mother Tongue (pie — totals across all 7 DAs)
    fig_mt_agg = go.Figure()
    total_mt_eng = int(df_da['mt_english'].sum())
    total_mt_fr = int(df_da['mt_french'].sum())
    total_mt_other = int(df_da['mt_other'].sum())
    fig_mt_agg.add_trace(go.Pie(
        labels=['English', 'French', 'Non-official languages'],
        values=[total_mt_eng, total_mt_fr, total_mt_other],
        textinfo='label+percent', textposition='auto',
        marker=dict(colors=['#667eea', '#764ba2', '#ff7f0e']),
        hovertemplate='<b>%{label}</b><br>%{value:,.0f} speakers (%{percent})<extra></extra>'))
    fig_mt_agg.update_layout(title='Mother Tongue Distribution (all 7 DAs combined)', height=380,
                              template='plotly_white', margin=dict(t=50, b=20),
                              showlegend=True, legend=dict(title='Language'))
    c_mt_agg = fig_mt_agg.to_html(include_plotlyjs=False, div_id="c-mt-agg", full_html=False)

    # D6: Aggregated Language Knowledge (pie — totals across all 7 DAs)
    fig_lk_agg = go.Figure()
    total_eng_only = int(df_da['lang_english'].sum())
    total_both = int(df_da['lang_both'].sum())
    total_neither = int(df_da['lang_neither'].sum())
    fig_lk_agg.add_trace(go.Pie(
        labels=['English only', 'English + French', 'Neither official'],
        values=[total_eng_only, total_both, total_neither],
        textinfo='label+percent', textposition='auto',
        marker=dict(colors=['#667eea', '#2ca02c', '#d62728']),
        hovertemplate='<b>%{label}</b><br>%{value:,.0f} people (%{percent})<extra></extra>'))
    fig_lk_agg.update_layout(title='Knowledge of Official Languages (all 7 DAs combined)', height=380,
                              template='plotly_white', margin=dict(t=50, b=20),
                              showlegend=True, legend=dict(title='Knowledge'))
    c_lk_agg = fig_lk_agg.to_html(include_plotlyjs=False, div_id="c-lk-agg", full_html=False)

    # Diversity summary stats
    total_nonoff_speakers = int(df_da['mt_other'].sum())
    pct_nonoff_overall = round(total_nonoff_speakers / df_da['mt_total'].sum() * 100, 0)
    total_ling_isolated = int(df_da['lang_neither'].sum())
    pct_ling_isolated = round(total_ling_isolated / df_da['lang_total'].sum() * 100, 0)

    # ===== Spatial Insights Queries =====
    conn4 = get_db_connection()
    try:
        df_density_street = pd.read_sql_query(
            "SELECT ba_street, COUNT(*) as buildings FROM building_assessment WHERE ba_street IS NOT NULL GROUP BY ba_street ORDER BY buildings DESC LIMIT 15", conn4)

        df_risk_vs_cva = pd.read_sql_query(
            """SELECT ba_risk_score, "CVA_2024" as cva FROM building_assessment
               WHERE ba_risk_score IS NOT NULL AND "CVA_2024" IS NOT NULL AND "CVA_2024" > 0""", conn4)

        df_vacancy_street = pd.read_sql_query(
            """SELECT ba_street,
                      SUM(CASE WHEN ba_is_vacant='YES' THEN 1 ELSE 0 END) as vacant,
                      COUNT(*) as total,
                      ROUND(SUM(CASE WHEN ba_is_vacant='YES' THEN 1.0 ELSE 0 END)/COUNT(*)*100, 1) as vacancy_pct
               FROM building_assessment WHERE ba_street IS NOT NULL
               GROUP BY ba_street HAVING total >= 3 ORDER BY vacancy_pct DESC LIMIT 12""", conn4)
    except Exception:
        df_density_street = pd.DataFrame()
        df_risk_vs_cva = pd.DataFrame()
        df_vacancy_street = pd.DataFrame()
    finally:
        conn4.close()

    # Spatial Chart 1: Building Density by Street
    fig_sp_density = go.Figure()
    if not df_density_street.empty:
        fig_sp_density.add_trace(go.Bar(y=df_density_street['ba_street'], x=df_density_street['buildings'], orientation='h',
                                         marker=dict(color='#667eea'),
                                         hovertemplate='<b>%{y}</b><br>%{x} buildings<extra></extra>'))
    fig_sp_density.update_layout(title='Building Density by Street (count)', height=420, template='plotly_white',
                                  showlegend=False, xaxis_title='Buildings', margin=dict(t=50, b=40, l=140))
    c_sp_density = fig_sp_density.to_html(include_plotlyjs=False, div_id="c-sp-density", full_html=False)

    # Spatial Chart 2: Risk Score vs Assessed Value (scatter)
    fig_sp_scatter = go.Figure()
    if not df_risk_vs_cva.empty:
        fig_sp_scatter.add_trace(go.Scatter(
            x=df_risk_vs_cva['ba_risk_score'], y=df_risk_vs_cva['cva'],
            mode='markers', marker=dict(size=6, color='#764ba2', opacity=0.5),
            hovertemplate='Risk: %{x}<br>CVA: $%{y:,.0f}<extra></extra>'))
    fig_sp_scatter.update_layout(title='Risk Score vs Assessed Value (CVA 2024)', height=420, template='plotly_white',
                                  showlegend=False, xaxis_title='Risk Score', yaxis_title='CVA ($)',
                                  margin=dict(t=50, b=50, l=80))
    c_sp_scatter = fig_sp_scatter.to_html(include_plotlyjs=False, div_id="c-sp-scatter", full_html=False)

    # Spatial Chart 3: Vacancy Clustering by Street
    fig_sp_vacancy = go.Figure()
    if not df_vacancy_street.empty:
        fig_sp_vacancy.add_trace(go.Bar(y=df_vacancy_street['ba_street'], x=df_vacancy_street['vacancy_pct'], orientation='h',
                                         marker=dict(color=['#d62728' if v > 20 else '#ff7f0e' if v > 10 else '#2ca02c' for v in df_vacancy_street['vacancy_pct']]),
                                         hovertemplate='<b>%{y}</b><br>Vacancy: %{x}%<br>(%{customdata[0]} of %{customdata[1]})<extra></extra>',
                                         customdata=list(zip(df_vacancy_street['vacant'], df_vacancy_street['total']))))
    fig_sp_vacancy.update_layout(title='Vacancy Rate by Street (%)', height=420, template='plotly_white',
                                  showlegend=False, xaxis_title='Vacancy %', margin=dict(t=50, b=40, l=140))
    c_sp_vacancy = fig_sp_vacancy.to_html(include_plotlyjs=False, div_id="c-sp-vacancy", full_html=False)

    # Census summary stats for header
    total_pop = int(df_da['pop'].sum())
    total_hh = int(df_da['total_hh'].sum())
    avg_med_income = int(df_da['median_income_hh'].mean())
    renter_pct = (df_da['hh_renter'].sum() / df_da['hh_tenure_total'].sum() * 100) if df_da['hh_tenure_total'].sum() > 0 else 0

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Analytics - Kensington Market</title>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            {get_theme_css()}
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: var(--bg); color: var(--text); }}
            header {{ background: var(--header-grad); color: white; padding: 20px; }}
            header h1 {{ margin-bottom: 5px; }}
            header p {{ opacity: 0.9; }}
            nav {{ background: var(--card-bg); box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
            nav ul {{ list-style: none; max-width: 1400px; margin: 0 auto; display: flex; gap: 0; }}
            nav a {{ display: block; padding: 15px 20px; color: var(--text-light); text-decoration: none; border-bottom: 3px solid transparent; }}
            nav a:hover {{ background: var(--hover-bg); border-bottom-color: #667eea; }}
            nav a.active {{ color: #667eea; border-bottom-color: #667eea; }}
            .container {{ max-width: 1400px; margin: 20px auto; padding: 0 20px; }}
            .chart-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 20px; }}
            .chart-card {{ background: var(--card-bg); padding: 20px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.08); }}
            .chart-card.full {{ grid-column: 1 / -1; }}
            .tabs {{ display: flex; flex-wrap: wrap; gap: 0; background: white; border-radius: 8px 8px 0 0; box-shadow: 0 2px 8px rgba(0,0,0,0.08); margin-bottom: 0; }}
            .tab-btn {{ padding: 12px 22px; border: none; background: transparent; cursor: pointer; font-size: 0.95em; font-weight: 500; color: #666; border-bottom: 3px solid transparent; transition: all 0.2s; white-space: nowrap; }}
            .tab-btn:hover {{ color: #333; background: #f8f8ff; }}
            .tab-btn.active {{ color: #667eea; border-bottom-color: #667eea; background: #f8f8ff; }}
            .tab-panel {{ display: none; animation: fadeIn 0.3s ease; }}
            .tab-panel.active {{ display: block; }}
            @keyframes fadeIn {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
            .tab-subtitle {{ color: #666; font-size: 0.9em; margin-bottom: 15px; }}
        </style>
    </head>
    <body>
        <header>
            <h1>Kensington Market Analytics</h1>
            <p>Deep-dive analysis | 35 charts across 8 subjects | Kensington Market Perimeter</p>
        </header>

        {get_nav_html('analytics')}

        <div class="container">
            <div class="tabs">
                <button class="tab-btn active" data-tab="heritage">Urban Character & Heritage</button>
                <button class="tab-btn" data-tab="built">Built Form & Morphology</button>
                <button class="tab-btn" data-tab="economic">Economic Analysis</button>
                <button class="tab-btn" data-tab="housing">Density & Housing</button>
                <button class="tab-btn" data-tab="risk">Risk & Vulnerability</button>
                <button class="tab-btn" data-tab="diversity">Cultural Diversity & Immigration</button>
                <button class="tab-btn" data-tab="spatial">Spatial Insights</button>
                <button class="tab-btn" data-tab="census">Census Demographics</button>
            </div>

            <div id="tab-heritage" class="tab-panel active">
                <div class="chart-grid" style="margin-top:20px;">
                    <div class="chart-card">{c_gentrify}</div>
                    <div class="chart-card">{c_decade}</div>
                    <div class="chart-card">{c_style}</div>
                    <div class="chart-card">{c_business}</div>
                </div>
            </div>

            <div id="tab-built" class="tab-panel">
                <div class="chart-grid" style="margin-top:20px;">
                    <div class="chart-card">{c_stories}</div>
                    <div class="chart-card">{c_morph}</div>
                    <div class="chart-card">{c_zoning}</div>
                    <div class="chart-card">{c_tenure}</div>
                </div>
            </div>

            <div id="tab-economic" class="tab-panel">
                <div class="chart-grid" style="margin-top:20px;">
                    <div class="chart-card">{c_cva}</div>
                    <div class="chart-card">{c_rent}</div>
                    <div class="chart-card">{c_permits}</div>
                    <div class="chart-card">{c_airbnb}</div>
                </div>
            </div>

            <div id="tab-housing" class="tab-panel">
                <div class="chart-grid" style="margin-top:20px;">
                    <div class="chart-card">{c_fsi}</div>
                    <div class="chart-card">{c_units}</div>
                </div>
            </div>

            <div id="tab-risk" class="tab-panel">
                <div class="chart-grid" style="margin-top:20px;">
                    <div class="chart-card">{c_risk_st}</div>
                    <div class="chart-card">{c_her_style}</div>
                    <div class="chart-card">{c_neglect}</div>
                    <div class="chart-card">{c_issues}</div>
                </div>
            </div>

            <div id="tab-diversity" class="tab-panel">
                <p class="tab-subtitle" style="margin-top:20px;">
                    2021 Census | 7 Dissemination Areas (Kensington Market) |
                    Non-official Mother Tongue: <strong>{pct_nonoff_overall:.0f}%</strong> ({total_nonoff_speakers:,} speakers) |
                    Linguistic Isolation: <strong>{pct_ling_isolated:.0f}%</strong> ({total_ling_isolated:,} people)
                </p>
                <div class="chart-grid">
                    <div class="chart-card">{c_mt_agg}</div>
                    <div class="chart-card">{c_lk_agg}</div>
                    <div class="chart-card">{c_da_mt}</div>
                    <div class="chart-card">{c_da_lang}</div>
                    <div class="chart-card">{c_da_nonoff}</div>
                    <div class="chart-card">{c_da_isolate}</div>
                </div>
            </div>

            <div id="tab-spatial" class="tab-panel">
                <p class="tab-subtitle" style="margin-top:20px;">
                    Spatial distribution patterns | Building density, risk-value correlation, vacancy clustering
                </p>
                <div class="chart-grid">
                    <div class="chart-card">{c_sp_density}</div>
                    <div class="chart-card">{c_sp_scatter}</div>
                    <div class="chart-card full">{c_sp_vacancy}</div>
                </div>
            </div>

            <div id="tab-census" class="tab-panel">
                <p class="tab-subtitle" style="margin-top:20px;">
                    2021 Census | 7 Dissemination Areas |
                    Total Pop: <strong>{total_pop:,}</strong> | Households: <strong>{total_hh:,}</strong> |
                    Avg Median HH Income: <strong>${avg_med_income:,}</strong> | Renter Rate: <strong>{renter_pct:.0f}%</strong>
                </p>
                <div class="chart-grid">
                    <div class="chart-card">{c_da_pop}</div>
                    <div class="chart-card">{c_da_age}</div>
                    <div class="chart-card">{c_da_medage}</div>
                    <div class="chart-card">{c_da_income}</div>
                    <div class="chart-card">{c_da_tenure}</div>
                    <div class="chart-card">{c_da_shelter}</div>
                    <div class="chart-card">{c_da_hhtype}</div>
                    <div class="chart-card">{c_da_density}</div>
                </div>
            </div>
        </div>

        <script>
        document.querySelectorAll('.tab-btn').forEach(function(btn) {{
            btn.addEventListener('click', function() {{
                var name = this.getAttribute('data-tab');
                document.querySelectorAll('.tab-panel').forEach(function(p) {{ p.classList.remove('active'); }});
                document.querySelectorAll('.tab-btn').forEach(function(b) {{ b.classList.remove('active'); }});
                document.getElementById('tab-' + name).classList.add('active');
                this.classList.add('active');
                setTimeout(function() {{ window.dispatchEvent(new Event('resize')); }}, 50);
            }});
        }});
        </script>
        <script>{get_theme_js()}</script>
    </body>
    </html>
    """
    return html

@app.route('/api/map_geojson/<table_name>')
def api_map_geojson(table_name):
    limit = request.args.get('limit', 50000, type=int)
    conn = get_db_connection()
    try:
        # Try to find geometry column
        df_sample = pd.read_sql_query(f"SELECT * FROM [{table_name}] LIMIT 1", conn)
        geom_col = None
        for col in df_sample.columns:
            if col.lower() in ['geometry', 'geom', 'wkt', 'shape', 'geometry_wkt']:
                geom_col = col
                break

        # Also check for lat/lon columns
        lat_col = None
        lon_col = None
        for col in df_sample.columns:
            cl = col.lower()
            if cl in ['geo_latitude', 'latitude', 'lat', 'y']:
                lat_col = col
            if cl in ['geo_longitude', 'longitude', 'lon', 'lng', 'long', 'x']:
                lon_col = col

        if not geom_col and not (lat_col and lon_col):
            return jsonify({'error': 'No geometry or lat/lon columns found in table'}), 400

        # Read full data
        df = pd.read_sql_query(f"SELECT * FROM [{table_name}] LIMIT {limit}", conn)

        if geom_col:
            # Convert WKT to geometry
            df['geometry'] = df[geom_col].apply(lambda x: loads(x) if isinstance(x, str) else None)
            gdf = gpd.GeoDataFrame(df, geometry='geometry', crs='EPSG:2952')
            # Reproject to WGS84 for web mapping
            gdf = gdf.to_crs('EPSG:4326')
            # Drop the original geometry column if different from 'geometry'
            if geom_col != 'geometry':
                gdf = gdf.drop(columns=[geom_col])
        else:
            # Build points from lat/lon (already WGS84)
            from shapely.geometry import Point as ShapelyPoint
            df = df.dropna(subset=[lat_col, lon_col])

            # For building_assessment, try to join with building footprint polygons
            if table_name == 'building_assessment':
                try:
                    # Load building footprints
                    footprints = pd.read_sql_query(
                        "SELECT geometry_wkt FROM building_mtm10", conn
                    )
                    footprints['geometry'] = footprints['geometry_wkt'].apply(
                        lambda x: loads(x) if isinstance(x, str) else None
                    )
                    footprints = footprints.dropna(subset=['geometry'])
                    gdf_fp = gpd.GeoDataFrame(footprints, geometry='geometry', crs='EPSG:2952')

                    # Convert assessment points to MTM10 for spatial join
                    df['geometry'] = df.apply(lambda r: ShapelyPoint(r[lon_col], r[lat_col]), axis=1)
                    gdf_pts = gpd.GeoDataFrame(df, geometry='geometry', crs='EPSG:4326')
                    gdf_pts = gdf_pts.to_crs('EPSG:2952')

                    # Spatial join: nearest footprint within 15m
                    gdf = gpd.sjoin_nearest(gdf_pts, gdf_fp[['geometry']], how='left', max_distance=15, distance_col='_join_dist')
                    # Use footprint polygon where matched, else keep point
                    matched = gdf['index_right'].notna()
                    if matched.any():
                        fp_geoms = gdf_fp.geometry.values
                        gdf.loc[matched, 'geometry'] = gdf.loc[matched, 'index_right'].astype(int).map(lambda i: fp_geoms[i])
                    gdf = gdf.drop(columns=['index_right', '_join_dist', lat_col, lon_col], errors='ignore')
                    gdf = gdf.set_crs('EPSG:2952')
                    gdf = gdf.to_crs('EPSG:4326')
                    # Remove duplicate rows from sjoin
                    gdf = gdf.drop_duplicates(subset=['id'] if 'id' in gdf.columns else None, keep='first')
                except Exception:
                    # Fallback to points if join fails
                    df['geometry'] = df.apply(lambda r: ShapelyPoint(r[lon_col], r[lat_col]), axis=1)
                    gdf = gpd.GeoDataFrame(df, geometry='geometry', crs='EPSG:4326')
                    gdf = gdf.drop(columns=[lat_col, lon_col])
            else:
                df['geometry'] = df.apply(lambda r: ShapelyPoint(r[lon_col], r[lat_col]), axis=1)
                gdf = gpd.GeoDataFrame(df, geometry='geometry', crs='EPSG:4326')
                gdf = gdf.drop(columns=[lat_col, lon_col])

        # Clip to Kensington Market boundary (unless loading the boundary itself)
        if table_name not in ('kensington_market_mtm10', 'kensington_chinatown_mtm10'):
            try:
                boundary_wkt = pd.read_sql_query(
                    "SELECT geometry_wkt FROM kensington_market_mtm10 LIMIT 1", conn
                ).iloc[0, 0]
                boundary_geom = loads(boundary_wkt)
                boundary_gdf = gpd.GeoDataFrame(geometry=[boundary_geom], crs='EPSG:2952')
                # Ensure gdf is in MTM10 for clipping
                if gdf.crs and gdf.crs.to_epsg() != 2952:
                    gdf_clip = gdf.to_crs('EPSG:2952')
                else:
                    gdf_clip = gdf
                gdf_clip = gpd.clip(gdf_clip, boundary_gdf)
                if not gdf_clip.empty:
                    gdf = gdf_clip.to_crs('EPSG:4326')
            except Exception:
                pass  # If clipping fails, return unclipped data

        # Drop columns that are all null (cleaner popups)
        gdf = gdf.dropna(axis=1, how='all')

        geojson_str = gdf.to_json()
        return jsonify(json.loads(geojson_str))
    except Exception as e:
        return jsonify({'error': str(e)}), 400
    finally:
        conn.close()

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

@app.route('/api/table_stats/<table_name>')
def api_table_stats(table_name):
    conn = get_db_connection()
    try:
        df = pd.read_sql_query(f"SELECT * FROM [{table_name}]", conn)
        stats = {}

        for col in df.columns:
            col_stats = {
                'type': 'TEXT' if df[col].dtype == 'object' else 'NUMBER' if df[col].dtype in ['int64', 'float64'] else 'OTHER',
                'null_count': int(df[col].isnull().sum()),
                'null_pct': round(df[col].isnull().sum() / len(df) * 100, 1)
            }

            if df[col].dtype in ['int64', 'float64']:
                col_stats['min'] = float(df[col].min()) if not df[col].isnull().all() else None
                col_stats['max'] = float(df[col].max()) if not df[col].isnull().all() else None
                col_stats['mean'] = float(df[col].mean()) if not df[col].isnull().all() else None
            else:
                col_stats['distinct'] = int(df[col].nunique())

            stats[col] = col_stats

        return jsonify(stats)
    except Exception as e:
        return jsonify({'error': str(e)}), 400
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
            if col.lower() in ['geometry', 'geom', 'wkt', 'shape', 'geometry_wkt']:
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
            if col.lower() in ['geometry', 'geom', 'wkt', 'shape', 'geometry_wkt']:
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

# ===== Feature 3: Building Detail API =====
@app.route('/api/building/<int:building_id>')
def api_building_detail(building_id):
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT * FROM building_assessment WHERE id = ?", (building_id,)).fetchone()
        if not row:
            return jsonify({'error': 'Building not found'}), 404
        return jsonify(dict(row))
    except Exception as e:
        return jsonify({'error': str(e)}), 400
    finally:
        conn.close()

# ===== Buffer Analysis API =====
BUFFER_TABLES = [
    'building_assessment',
    'street_tree_data___4326_mtm10',
    'bicycle_parking_map_data___2952_mtm10',
    'heritage_register_address_points_wgs84_mtm10',
    'health_services___2952_mtm10',
    'school_locations_all_types_data___2952_mtm10',
    'community_housing_data___4326_mtm10',
    'green_spaces___4326_mtm10',
    'parking_lot___2952_mtm10',
]

def _get_building_point_2952(conn, building_id):
    """Get a building's point in EPSG:2952 from building_assessment."""
    row = conn.execute("SELECT * FROM building_assessment WHERE id = ?", (building_id,)).fetchone()
    if not row:
        return None, None, None
    d = dict(row)
    address = d.get('ba_full_address') or d.get('ba_street') or ''
    # Try WKT geometry first
    for col in ['geometry', 'geom', 'wkt', 'shape', 'geometry_wkt']:
        if col in d and d[col] and isinstance(d[col], str):
            try:
                geom = loads(d[col])
                pt = geom.centroid
                return pt, address, 2952
            except Exception:
                pass
    # Fallback: lat/lon columns (case-insensitive lookup)
    lat = lon = None
    for k, v in d.items():
        kl = k.lower()
        if kl in ('geo_latitude', 'latitude', 'lat', 'y') and v:
            lat = v
        if kl in ('geo_longitude', 'longitude', 'lon', 'lng', 'long', 'x') and v:
            lon = v
    if lat and lon:
        from shapely.geometry import Point as ShapelyPoint
        pt_4326 = ShapelyPoint(float(lon), float(lat))
        transformer = Transformer.from_crs('EPSG:4326', 'EPSG:2952', always_xy=True)
        x2, y2 = transformer.transform(pt_4326.x, pt_4326.y)
        return ShapelyPoint(x2, y2), address, 2952
    return None, None, None

def _count_features_in_buffer(conn, table_name, buffer_geom_2952):
    """Count features from a table that fall within the buffer polygon (EPSG:2952)."""
    try:
        sample = pd.read_sql_query(f"SELECT * FROM [{table_name}] LIMIT 1", conn)
        geom_col = None
        lat_col = lon_col = None
        for col in sample.columns:
            if col.lower() in ['geometry', 'geom', 'wkt', 'shape', 'geometry_wkt']:
                geom_col = col
                break
        if not geom_col:
            for col in sample.columns:
                cl = col.lower()
                if cl in ['geo_latitude', 'latitude', 'lat', 'y']:
                    lat_col = col
                if cl in ['geo_longitude', 'longitude', 'lon', 'lng', 'long', 'x']:
                    lon_col = col
        if not geom_col and not (lat_col and lon_col):
            return None
        df = pd.read_sql_query(f"SELECT * FROM [{table_name}] LIMIT 50000", conn)
        if geom_col:
            df['_geom'] = df[geom_col].apply(lambda x: loads(x).centroid if isinstance(x, str) else None)
            df = df.dropna(subset=['_geom'])
            count = sum(1 for g in df['_geom'] if buffer_geom_2952.contains(g))
        else:
            df = df.dropna(subset=[lat_col, lon_col])
            transformer = Transformer.from_crs('EPSG:4326', 'EPSG:2952', always_xy=True)
            count = 0
            for _, r in df.iterrows():
                x2, y2 = transformer.transform(float(r[lon_col]), float(r[lat_col]))
                from shapely.geometry import Point as ShapelyPoint
                if buffer_geom_2952.contains(ShapelyPoint(x2, y2)):
                    count += 1
        return count
    except Exception:
        return None

@app.route('/api/buffer_analysis')
def api_buffer_analysis():
    building_id = request.args.get('building_id', type=int)
    radius_m = request.args.get('radius_m', 100, type=int)
    radius_m = min(radius_m, 500)
    if not building_id:
        return jsonify({'error': 'building_id required'}), 400
    conn = get_db_connection()
    try:
        pt, address, srid = _get_building_point_2952(conn, building_id)
        if pt is None:
            return jsonify({'error': 'Building not found or has no geometry'}), 404
        buffer_2952 = pt.buffer(radius_m)
        # Transform buffer to 4326 for GeoJSON
        transformer_back = Transformer.from_crs('EPSG:2952', 'EPSG:4326', always_xy=True)
        from shapely.ops import transform as shapely_transform
        buffer_4326 = shapely_transform(lambda x, y, z=None: transformer_back.transform(x, y), buffer_2952)
        buffer_geojson = {
            'type': 'Feature',
            'geometry': mapping(buffer_4326),
            'properties': {'radius_m': radius_m, 'building_id': building_id}
        }
        nearby = {}
        for tbl in BUFFER_TABLES:
            if tbl == 'building_assessment':
                label = 'Other buildings'
            else:
                label = tbl.replace('_mtm10', '').replace('___', ' - ').replace('_', ' ').title()
                if len(label) > 35:
                    label = label[:35] + '...'
            c = _count_features_in_buffer(conn, tbl, buffer_2952)
            if c is not None and c > 0:
                if tbl == 'building_assessment':
                    c = max(c - 1, 0)  # exclude the building itself
                if c > 0:
                    nearby[label] = c
        return jsonify({
            'buffer_geojson': buffer_geojson,
            'building_address': address,
            'radius_m': radius_m,
            'nearby': nearby
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 400
    finally:
        conn.close()

@app.route('/api/nearby_data')
def api_nearby_data():
    building_id = request.args.get('building_id', type=int)
    if not building_id:
        return jsonify({'error': 'building_id required'}), 400
    conn = get_db_connection()
    try:
        pt, address, srid = _get_building_point_2952(conn, building_id)
        if pt is None:
            return jsonify({'error': 'Building not found or has no geometry'}), 404
        buffer_2952 = pt.buffer(150)
        nearby = {}
        for tbl in BUFFER_TABLES:
            if tbl == 'building_assessment':
                label = 'Other buildings'
            else:
                label = tbl.replace('_mtm10', '').replace('___', ' - ').replace('_', ' ').title()
                if len(label) > 35:
                    label = label[:35] + '...'
            c = _count_features_in_buffer(conn, tbl, buffer_2952)
            if c is not None and c > 0:
                if tbl == 'building_assessment':
                    c = max(c - 1, 0)
                if c > 0:
                    nearby[label] = c
        return jsonify({'nearby': nearby, 'building_address': address})
    except Exception as e:
        return jsonify({'error': str(e)}), 400
    finally:
        conn.close()

# ===== Feature 5: Cross-Tab Analysis =====
CROSSTAB_WHITELIST = {
    'Risk': ['ba_risk_band', 'ba_condition_rating', 'ba_is_neglected', 'ba_is_vacant', 'ba_has_heritage', 'COMPOUND_VULNERABILITY_LEVEL'],
    'Heritage': ['HCD_CONTRIBUTING', 'ARCHITECTURAL_STYLE', 'CONSTRUCTION_DECADE', 'GENTRIFICATION_PRESSURE', 'HERITAGE_REGISTER_STATUS'],
    'Economic': ['ba_business_category', 'TENURE_ESTIMATE', 'COMMERCIAL_RENT_TIER', 'VACANCY_STATUS'],
    'Built Form': ['ba_building_type', 'ba_stories', 'ba_facade_material', 'ZN_ZONE_CODE', 'MORPHOLOGICAL_ZONE', 'DWELLING_UNIT_CATEGORY'],
    'Location': ['ba_street', 'WARD_NAME', 'ba_neighbourhood'],
}
CROSSTAB_ALL_COLS = []
for cols in CROSSTAB_WHITELIST.values():
    CROSSTAB_ALL_COLS.extend(cols)

@app.route('/crosstab')
def crosstab_page():
    # Human-readable labels for cross-tab dropdowns
    ct_label_map = {
        'ba_risk_band': 'Risk Level', 'ba_condition_rating': 'Condition', 'ba_is_neglected': 'Neglected',
        'ba_is_vacant': 'Vacant', 'ba_has_heritage': 'Heritage', 'COMPOUND_VULNERABILITY_LEVEL': 'Vulnerability Level',
        'HCD_CONTRIBUTING': 'HCD Contributing', 'ARCHITECTURAL_STYLE': 'Arch. Style',
        'CONSTRUCTION_DECADE': 'Built Decade', 'GENTRIFICATION_PRESSURE': 'Gentrification',
        'HERITAGE_REGISTER_STATUS': 'Heritage Register',
        'ba_business_category': 'Business', 'TENURE_ESTIMATE': 'Tenure',
        'COMMERCIAL_RENT_TIER': 'Rent Tier', 'VACANCY_STATUS': 'Vacancy Status',
        'ba_building_type': 'Building Type', 'ba_stories': 'Storeys',
        'ba_facade_material': 'Facade Material', 'ZN_ZONE_CODE': 'Zoning',
        'MORPHOLOGICAL_ZONE': 'Morpho. Zone', 'DWELLING_UNIT_CATEGORY': 'Unit Category',
        'ba_street': 'Street', 'WARD_NAME': 'Ward', 'ba_neighbourhood': 'Neighbourhood',
    }
    # Build grouped options for dropdowns
    options_html = ''
    for group, cols in CROSSTAB_WHITELIST.items():
        options_html += f'<optgroup label="{group}">'
        for c in cols:
            label = ct_label_map.get(c, c)
            options_html += f'<option value="{c}">{label}</option>'
        options_html += '</optgroup>'

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Cross-Tab Analysis - Kensington GIS</title>
        <script src="https://cdn.plot.ly/plotly-2.24.1.min.js"></script>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            {get_theme_css()}
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: var(--bg); color: var(--text); }}
            header {{ background: var(--header-grad); color: white; padding: 20px; }}
            header h1 {{ margin-bottom: 5px; }}
            nav {{ background: var(--card-bg); box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
            nav ul {{ list-style: none; max-width: 1400px; margin: 0 auto; display: flex; gap: 0; }}
            nav a {{ display: block; padding: 15px 20px; color: var(--text-light); text-decoration: none; border-bottom: 3px solid transparent; }}
            nav a:hover {{ background: var(--hover-bg); border-bottom-color: #667eea; }}
            nav a.active {{ color: #667eea; border-bottom-color: #667eea; }}
            .container {{ max-width: 1400px; margin: 20px auto; padding: 0 20px; }}
            .controls {{ background: var(--card-bg); padding: 20px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); margin-bottom: 20px; display: flex; gap: 15px; align-items: center; flex-wrap: wrap; }}
            select {{ padding: 8px 12px; border: 1px solid var(--border-med); border-radius: 4px; min-width: 200px; background: var(--input-bg); color: var(--text); }}
            button {{ padding: 8px 16px; background: #667eea; color: white; border: none; border-radius: 4px; cursor: pointer; }}
            button:hover {{ background: #764ba2; }}
            .result-card {{ background: var(--card-bg); padding: 20px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.08); margin-bottom: 20px; }}
            .ct-table {{ width: 100%; border-collapse: collapse; font-size: 0.85em; margin-top: 10px; }}
            .ct-table th {{ background: var(--table-header); color: white; padding: 8px 10px; text-align: center; font-weight: 500; }}
            .ct-table td {{ padding: 6px 10px; border: 1px solid #eee; text-align: center; }}
            .ct-table tr:hover {{ background: var(--hover-bg); }}
            .ct-table td:first-child {{ text-align: left; font-weight: 600; background: #f8f8ff; }}
            .ct-table thead th {{ vertical-align: bottom; }}
        </style>
    </head>
    <body>
        <header>
            <h1>Cross-Tab Analysis</h1>
            <p>Cross-tabulate building assessment variables | Heatmap + Table</p>
        </header>

        {get_nav_html('crosstab')}

        <div class="container">
            <div class="controls" style="flex-direction:column;align-items:stretch;">
                <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
                    <button class="preset-combo" data-v1="ba_risk_band" data-v2="CONSTRUCTION_DECADE" style="font-size:0.8em;padding:6px 12px;background:#764ba2;">Risk x Era</button>
                    <button class="preset-combo" data-v1="ba_has_heritage" data-v2="GENTRIFICATION_PRESSURE" style="font-size:0.8em;padding:6px 12px;background:#764ba2;">Heritage x Gentrification</button>
                    <button class="preset-combo" data-v1="ba_building_type" data-v2="ZN_ZONE_CODE" style="font-size:0.8em;padding:6px 12px;background:#764ba2;">Type x Zoning</button>
                    <button class="preset-combo" data-v1="ba_condition_rating" data-v2="ARCHITECTURAL_STYLE" style="font-size:0.8em;padding:6px 12px;background:#764ba2;">Condition x Style</button>
                </div>
                <div style="display:flex;gap:15px;align-items:center;flex-wrap:wrap;">
                    <label><strong>Variable 1 (rows):</strong></label>
                    <select id="var1">
                        <option value="">Select...</option>
                        {options_html}
                    </select>
                    <label><strong>Variable 2 (columns):</strong></label>
                    <select id="var2">
                        <option value="">Select...</option>
                        {options_html}
                    </select>
                    <button id="btnGenerate">Generate Cross-Tab</button>
                </div>
                <div style="display:flex;gap:15px;align-items:center;margin-top:8px;">
                    <strong style="font-size:0.85em;">Display:</strong>
                    <label style="font-size:0.85em;cursor:pointer;"><input type="radio" name="ctNorm" value="raw" checked> Raw Counts</label>
                    <label style="font-size:0.85em;cursor:pointer;"><input type="radio" name="ctNorm" value="row"> Row %</label>
                    <label style="font-size:0.85em;cursor:pointer;"><input type="radio" name="ctNorm" value="col"> Column %</label>
                </div>
            </div>
            <div id="heatmapDiv" class="result-card" style="display:none;"></div>
            <div id="tableDiv" class="result-card" style="display:none;"></div>
            <div id="summaryDiv" class="result-card" style="display:none;"></div>
        </div>

        <script>
        var ctData = null;
        var ctV1 = '';
        var ctV2 = '';

        function generateCrossTab() {{
            var v1 = document.getElementById('var1').value;
            var v2 = document.getElementById('var2').value;
            if (!v1 || !v2) {{ alert('Select both variables'); return; }}
            if (v1 === v2) {{ alert('Select two different variables'); return; }}
            ctV1 = v1;
            ctV2 = v2;

            fetch('/api/crosstab?var1=' + encodeURIComponent(v1) + '&var2=' + encodeURIComponent(v2))
                .then(function(r) {{ return r.json(); }})
                .then(function(data) {{
                    if (data.error) {{ alert(data.error); return; }}
                    ctData = data;

                    // Heatmap (always raw counts)
                    var heatTrace = {{
                        z: data.values,
                        x: data.cols,
                        y: data.rows,
                        type: 'heatmap',
                        colorscale: 'YlOrRd',
                        hovertemplate: '<b>%{{y}}</b> x <b>%{{x}}</b><br>Count: %{{z}}<extra></extra>'
                    }};
                    var layout = {{
                        title: ctV1 + ' vs ' + ctV2,
                        height: 400 + data.rows.length * 15,
                        margin: {{t: 60, l: 200, r: 30, b: 100}},
                        xaxis: {{tickangle: -45}},
                        template: 'plotly_white'
                    }};
                    document.getElementById('heatmapDiv').style.display = 'block';
                    Plotly.newPlot('heatmapDiv', [heatTrace], layout);

                    renderCrossTabTable();
                }})
                .catch(function(err) {{ alert('Error: ' + err.message); }});
        }}

        function renderCrossTabTable() {{
            if (!ctData) return;
            var data = ctData;
            var normMode = document.querySelector('input[name="ctNorm"]:checked').value;
            var maxVal = 0;
            data.values.forEach(function(row) {{ row.forEach(function(v) {{ if (v > maxVal) maxVal = v; }}); }});

            // Compute column totals
            var colTotals = new Array(data.cols.length).fill(0);
            data.values.forEach(function(row) {{ row.forEach(function(v, ci) {{ colTotals[ci] += v; }}); }});
            var grandTotal = colTotals.reduce(function(a, b) {{ return a + b; }}, 0);

            var thtml = '<h3 style="color:#667eea;margin-bottom:10px;">Cross-Tabulation: ' + ctV1 + ' vs ' + ctV2 + '</h3>';
            thtml += '<div style="overflow-x:auto;"><table class="ct-table"><thead><tr><th style="text-align:left;">' + ctV1 + ' \\\\ ' + ctV2 + '</th>';
            data.cols.forEach(function(c) {{ thtml += '<th style="writing-mode:vertical-lr;transform:rotate(180deg);max-width:40px;font-size:0.8em;padding:8px 4px;">' + c + '</th>'; }});
            thtml += '<th style="background:#764ba2;">Total</th></tr></thead><tbody>';

            var strongestVal = 0;
            var strongestCell = '';

            data.rows.forEach(function(r, ri) {{
                thtml += '<tr><td>' + r + '</td>';
                var rowTotal = 0;
                data.values[ri].forEach(function(v) {{ rowTotal += v; }});
                data.values[ri].forEach(function(v, ci) {{
                    var displayVal;
                    if (normMode === 'row') {{
                        displayVal = rowTotal > 0 ? (v / rowTotal * 100).toFixed(1) + '%' : '0%';
                    }} else if (normMode === 'col') {{
                        displayVal = colTotals[ci] > 0 ? (v / colTotals[ci] * 100).toFixed(1) + '%' : '0%';
                    }} else {{
                        displayVal = v;
                    }}
                    var bg = v > 0 ? 'rgba(102,126,234,' + Math.min(v / (maxVal || 1) * 0.5 + 0.05, 0.6) + ')' : '';
                    var bold = (v === maxVal && v > 0) ? 'font-weight:700;' : '';
                    thtml += '<td style="background:' + bg + ';' + bold + '">' + displayVal + '</td>';
                    if (v > strongestVal) {{ strongestVal = v; strongestCell = r + ' x ' + data.cols[ci]; }}
                }});
                thtml += '<td style="font-weight:600;background:#f0f0f0;">' + rowTotal + '</td></tr>';
            }});

            // Column totals row
            thtml += '<tr style="background:#f0f0f0;font-weight:600;"><td>Total</td>';
            colTotals.forEach(function(ct) {{ thtml += '<td>' + ct + '</td>'; }});
            thtml += '<td style="background:#e0e0e0;">' + grandTotal + '</td></tr>';

            thtml += '</tbody></table></div>';
            document.getElementById('tableDiv').style.display = 'block';
            document.getElementById('tableDiv').innerHTML = thtml;

            // Summary stats
            var shtml = '<div style="font-size:0.85em;color:#555;">';
            shtml += '<strong>Total records:</strong> ' + grandTotal;
            shtml += ' | <strong>Rows:</strong> ' + data.rows.length;
            shtml += ' | <strong>Columns:</strong> ' + data.cols.length;
            shtml += ' | <strong>Strongest cell:</strong> ' + strongestCell + ' (' + strongestVal + ')';
            shtml += ' | <em>Note: Chi-square test recommended for significance.</em>';
            shtml += '</div>';
            document.getElementById('summaryDiv').style.display = 'block';
            document.getElementById('summaryDiv').innerHTML = shtml;
        }}

        document.getElementById('btnGenerate').addEventListener('click', generateCrossTab);

        // Preset combo buttons
        document.querySelectorAll('.preset-combo').forEach(function(btn) {{
            btn.addEventListener('click', function() {{
                var v1 = this.getAttribute('data-v1');
                var v2 = this.getAttribute('data-v2');
                document.getElementById('var1').value = v1;
                document.getElementById('var2').value = v2;
                generateCrossTab();
            }});
        }});

        // Normalize toggle re-renders table
        document.querySelectorAll('input[name="ctNorm"]').forEach(function(radio) {{
            radio.addEventListener('change', function() {{
                if (ctData) renderCrossTabTable();
            }});
        }});
        </script>
        <script>{get_theme_js()}</script>
    </body>
    </html>
    """
    return html

@app.route('/api/crosstab')
def api_crosstab():
    var1 = request.args.get('var1', '')
    var2 = request.args.get('var2', '')

    if var1 not in CROSSTAB_ALL_COLS or var2 not in CROSSTAB_ALL_COLS:
        return jsonify({'error': 'Invalid variable. Must be one of: ' + ', '.join(CROSSTAB_ALL_COLS)}), 400

    conn = get_db_connection()
    try:
        # Use bracket notation for safety with uppercase/special columns
        query = f'SELECT [{var1}], [{var2}], COUNT(*) as count FROM building_assessment WHERE [{var1}] IS NOT NULL AND [{var2}] IS NOT NULL GROUP BY [{var1}], [{var2}]'
        df = pd.read_sql_query(query, conn)
        if df.empty:
            return jsonify({'rows': [], 'cols': [], 'values': []})

        # Pivot into matrix
        pivot = df.pivot_table(index=var1, columns=var2, values='count', fill_value=0, aggfunc='sum')
        rows = [str(r) for r in pivot.index.tolist()]
        cols = [str(c) for c in pivot.columns.tolist()]
        values = pivot.values.astype(int).tolist()

        return jsonify({'rows': rows, 'cols': cols, 'values': values})
    except Exception as e:
        return jsonify({'error': str(e)}), 400
    finally:
        conn.close()

# ===== Feature 6: DA Choropleth API =====
DA_CHOROPLETH_WHITELIST = [
    'COL2___Chi', 'COL5___Chi',
    'COL14___\u00c2', 'COL11___\u00c2', 'COL12___\u00c2', 'COL13___\u00c2',
    'COL69___Re', 'COL133___R', 'COL135___R',
    'COL56___M', 'COL57___M', 'COL148___R', 'COL150___R', 'COL157___R',
    'COL191___C', 'COL193___C', 'COL200___L',
]

@app.route('/api/da_choropleth')
def api_da_choropleth():
    variable = request.args.get('variable', '')
    if variable not in DA_CHOROPLETH_WHITELIST:
        return jsonify({'error': 'Invalid variable'}), 400

    conn = get_db_connection()
    try:
        df = pd.read_sql_query(
            f'SELECT ADIDU, geometry_wkt, [{variable}] as value FROM aires_de_diffusion_kensington_chinatown_mtm10',
            conn
        )
        if df.empty:
            return jsonify({'error': 'No data found'}), 404

        # Convert WKT (EPSG:2952) to GeoJSON (EPSG:4326)
        from shapely.wkt import loads as wkt_loads
        df['geometry'] = df['geometry_wkt'].apply(lambda x: wkt_loads(x) if isinstance(x, str) else None)
        gdf = gpd.GeoDataFrame(df, geometry='geometry', crs='EPSG:2952')
        gdf = gdf.to_crs('EPSG:4326')
        gdf = gdf.drop(columns=['geometry_wkt'])

        # Compute 5 equal-interval breaks for coloring
        vals = gdf['value'].dropna().astype(float)
        if len(vals) == 0:
            return jsonify({'error': 'No numeric values'}), 400

        vmin, vmax = float(vals.min()), float(vals.max())
        interval = (vmax - vmin) / 5 if vmax > vmin else 1
        choropleth_colors = ['#ffffcc', '#c7e9b4', '#7fcdbb', '#41b6c4', '#253494']

        def get_fill_color(v):
            if v is None or pd.isna(v):
                return '#cccccc'
            v = float(v)
            idx = min(int((v - vmin) / interval), 4) if interval > 0 else 0
            return choropleth_colors[idx]

        gdf['fill_color'] = gdf['value'].apply(get_fill_color)
        gdf['variable_name'] = variable

        geojson_str = gdf.to_json()
        return jsonify(json.loads(geojson_str))
    except Exception as e:
        return jsonify({'error': str(e)}), 400
    finally:
        conn.close()

@app.route('/export/pdf_report')
def pdf_report():
    """Generate a standalone HTML/PDF report with summary stats, charts, and tables."""
    stats = get_summary_stats()
    conn = get_db_connection()
    try:
        df_building_type = pd.read_sql_query(
            "SELECT ba_building_type as type, COUNT(*) as count FROM building_assessment WHERE ba_building_type IS NOT NULL GROUP BY ba_building_type ORDER BY count DESC", conn)
        df_risk = pd.read_sql_query(
            "SELECT ba_risk_band as band, COUNT(*) as count FROM building_assessment WHERE ba_risk_band IS NOT NULL GROUP BY ba_risk_band ORDER BY count DESC", conn)
        df_street = pd.read_sql_query(
            "SELECT * FROM v_street_summary ORDER BY building_count DESC LIMIT 12", conn)
    finally:
        conn.close()

    vacancy_rate = round(stats['vacant_count'] / max(stats['building_count'], 1) * 100, 1)
    heritage_pct = round(stats['heritage_count'] / max(stats['building_count'], 1) * 100, 1)
    risk_pct = round(stats['critical_count'] / max(stats['building_count'], 1) * 100, 1)

    # Building type breakdown table rows
    type_rows = ''
    for _, r in df_building_type.iterrows():
        pct = round(r['count'] / max(stats['building_count'], 1) * 100, 1)
        type_rows += f'<tr><td>{r["type"]}</td><td>{r["count"]}</td><td>{pct}%</td></tr>'

    # Risk distribution table rows
    risk_rows = ''
    risk_order = ['Critical', 'High', 'Elevated', 'Moderate', 'Low']
    risk_colors = {'Critical': '#d62728', 'High': '#ff7f0e', 'Elevated': '#ffd700', 'Moderate': '#2ca02c', 'Low': '#1f77b4'}
    if not df_risk.empty:
        df_risk['order'] = df_risk['band'].apply(lambda x: risk_order.index(x) if x in risk_order else 99)
        df_risk = df_risk.sort_values('order')
    for _, r in df_risk.iterrows():
        color = risk_colors.get(r['band'], '#999')
        pct = round(r['count'] / max(stats['building_count'], 1) * 100, 1)
        risk_rows += f'<tr><td style="color:{color};font-weight:600;">{r["band"]}</td><td>{r["count"]}</td><td>{pct}%</td></tr>'

    # Street summary table rows
    street_rows = ''
    if not df_street.empty:
        for _, r in df_street.iterrows():
            val = f"${r['avg_assessed_value']:,.0f}" if pd.notna(r['avg_assessed_value']) else 'N/A'
            street_rows += f"""<tr>
                <td style="font-weight:600;">{r['ba_street']}</td>
                <td>{r['building_count']}</td>
                <td>{r['avg_condition']:.1f}</td>
                <td>{r['avg_risk']:.0f}</td>
                <td>{r['buildings_with_issues']}</td>
                <td>{r['vacant_storefronts']}</td>
                <td>{r['heritage_buildings']}</td>
                <td>{val}</td>
            </tr>"""

    # Generate Plotly chart divs
    fig_types = go.Figure(go.Pie(
        labels=df_building_type['type'].tolist() if not df_building_type.empty else [],
        values=df_building_type['count'].tolist() if not df_building_type.empty else [],
        marker=dict(colors=['#667eea', '#764ba2', '#f58231', '#42d4f4', '#bfef45', '#e6194b']),
        textinfo='label+percent', textposition='auto'
    ))
    fig_types.update_layout(title='Building Types', height=350, template='plotly_white', margin=dict(t=50, b=20))
    chart_types_html = fig_types.to_html(include_plotlyjs='cdn', div_id="rpt-chart-types", full_html=False)

    fig_risk = go.Figure()
    if not df_risk.empty:
        for _, row in df_risk.iterrows():
            b = row['band']
            fig_risk.add_trace(go.Bar(x=[b], y=[row['count']], name=b, marker=dict(color=risk_colors.get(b, '#999'))))
    fig_risk.update_layout(title='Risk Distribution', height=350, template='plotly_white', showlegend=True, barmode='group',
                           xaxis_title='Risk Band', yaxis_title='Buildings', margin=dict(t=50, b=40))
    chart_risk_html = fig_risk.to_html(include_plotlyjs=False, div_id="rpt-chart-risk", full_html=False)

    now = datetime.now().strftime('%Y-%m-%d %H:%M')

    report_html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Kensington Market GIS Report - {now}</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: white; color: #333; max-width: 1100px; margin: 0 auto; padding: 30px; }}
        h1 {{ font-size: 1.6em; color: #667eea; margin-bottom: 4px; }}
        h2 {{ font-size: 1.1em; color: #444; margin: 24px 0 10px; border-bottom: 2px solid #667eea; padding-bottom: 4px; }}
        .subtitle {{ color: #888; font-size: 0.9em; margin-bottom: 20px; }}
        .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 20px; }}
        .kpi {{ background: #f8f9ff; border-radius: 8px; padding: 14px; text-align: center; border-top: 3px solid #667eea; }}
        .kpi .val {{ font-size: 1.5em; font-weight: 700; color: #667eea; }}
        .kpi .lbl {{ font-size: 0.8em; color: #888; margin-top: 2px; }}
        .chart-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }}
        .chart-box {{ border: 1px solid #eee; border-radius: 8px; padding: 10px; }}
        table {{ width: 100%; border-collapse: collapse; font-size: 0.85em; margin-bottom: 16px; }}
        th {{ background: #667eea; color: white; padding: 8px 10px; text-align: left; font-weight: 500; }}
        td {{ padding: 7px 10px; border-bottom: 1px solid #eee; }}
        tr:hover {{ background: #f5f7ff; }}
        .footer {{ margin-top: 30px; padding-top: 12px; border-top: 1px solid #ddd; font-size: 0.78em; color: #999; text-align: center; }}
        @media print {{
            body {{ padding: 10px; font-size: 10pt; }}
            .kpi-grid {{ display: block; }}
            .kpi {{ display: inline-block; width: 23%; margin: 4px; }}
            .chart-row {{ display: block; }}
            .chart-box {{ margin-bottom: 12px; break-inside: avoid; }}
            table {{ font-size: 8pt; }}
        }}
    </style>
</head>
<body>
    <h1>Kensington Market GIS Report</h1>
    <p class="subtitle">Building Assessment & Urban Analysis | Generated {now} | EPSG:2952</p>

    <h2>Summary Statistics</h2>
    <div class="kpi-grid">
        <div class="kpi"><div class="val">{stats['building_count']:,}</div><div class="lbl">Buildings Assessed</div></div>
        <div class="kpi"><div class="val">{stats['heritage_count']}</div><div class="lbl">Heritage ({heritage_pct}%)</div></div>
        <div class="kpi"><div class="val">{stats['vacant_count']}</div><div class="lbl">Vacant ({vacancy_rate}%)</div></div>
        <div class="kpi"><div class="val" style="color:#d62728;">{stats['critical_count']}</div><div class="lbl">Critical/High Risk ({risk_pct}%)</div></div>
    </div>
    <div class="kpi-grid">
        <div class="kpi"><div class="val">{stats['priority_count']}</div><div class="lbl">Priority Buildings</div></div>
        <div class="kpi"><div class="val">{stats['avg_condition']}</div><div class="lbl">Avg Condition (1-5)</div></div>
        <div class="kpi"><div class="val">{stats['streets']}</div><div class="lbl">Streets</div></div>
        <div class="kpi"><div class="val">{stats['table_count']}</div><div class="lbl">Data Layers</div></div>
    </div>

    <h2>Charts</h2>
    <div class="chart-row">
        <div class="chart-box">{chart_types_html}</div>
        <div class="chart-box">{chart_risk_html}</div>
    </div>

    <h2>Building Type Breakdown</h2>
    <table>
        <thead><tr><th>Type</th><th>Count</th><th>%</th></tr></thead>
        <tbody>{type_rows}</tbody>
    </table>

    <h2>Risk Distribution</h2>
    <table>
        <thead><tr><th>Risk Band</th><th>Count</th><th>%</th></tr></thead>
        <tbody>{risk_rows}</tbody>
    </table>

    <h2>Street-Level Summary</h2>
    <table>
        <thead>
            <tr><th>Street</th><th>Buildings</th><th>Avg Condition</th><th>Avg Risk</th><th>Issues</th><th>Vacant</th><th>Heritage</th><th>Avg Value</th></tr>
        </thead>
        <tbody>{street_rows}</tbody>
    </table>

    <div class="footer">
        Kensington Market GIS Dashboard | {stats['building_count']:,} buildings | {stats['db_size_mb']:,.0f} MB database | Report generated {now}
    </div>
</body>
</html>"""

    # Try weasyprint for PDF conversion
    try:
        from weasyprint import HTML as WeasyHTML
        pdf_bytes = WeasyHTML(string=report_html).write_pdf()
        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f'kensington_report_{datetime.now().strftime("%Y%m%d")}.pdf'
        )
    except ImportError:
        # Fall back to HTML with print-friendly design
        from flask import Response
        return Response(report_html, mimetype='text/html')

if __name__ == '__main__':
    print(f"Starting Kensington GIS Web Interface...")
    print(f"Database: {DB_PATH}")
    port = int(os.environ.get('PORT', 5000))
    print(f"Open your browser and navigate to: http://localhost:{port}")
    app.run(debug=os.environ.get('FLASK_DEBUG', '1') == '1', host='0.0.0.0', port=port)
