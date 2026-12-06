"""
SmartPark Live ER Diagram Generator
Introspects MySQL database directly, generates accurate Mermaid .mmd,
crisp diagram PNG, and PDF documentation with table dictionary and relationships.
"""

import sys
import base64
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter, landscape, A4
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

# Add backend to path
BASE_DIR = Path(r"C:\Users\RAJ GATTUWAR\Desktop\spm")
sys.path.insert(0, str(BASE_DIR / 'backend'))

from database.connection import fetch_all
from config import Config

ERD_DIR = BASE_DIR / 'docs' / 'er_diagram'
ERD_DIR.mkdir(parents=True, exist_ok=True)
MMD_PATH = ERD_DIR / 'smartpark_final_erd.mmd'
PNG_PATH = ERD_DIR / 'smartpark_final_erd.png'
PDF_PATH = ERD_DIR / 'smartpark_final_erd.pdf'

def introspect_database():
    db_name = Config.DB_NAME
    
    # 1. Fetch tables
    tables = fetch_all("""
        SELECT table_name AS t_name
        FROM information_schema.tables 
        WHERE table_schema = %s AND table_type = 'BASE TABLE'
        ORDER BY table_name;
    """, (db_name,))
    table_names = [t.get('t_name') or list(t.values())[0] for t in tables]
    
    # 2. Fetch columns
    columns_raw = fetch_all("""
        SELECT 
            table_name AS t_name, 
            column_name AS c_name, 
            data_type AS d_type, 
            column_key AS c_key, 
            is_nullable AS is_null, 
            column_default AS c_default
        FROM information_schema.columns
        WHERE table_schema = %s
        ORDER BY table_name, ordinal_position;
    """, (db_name,))
    
    columns_by_table = {}
    for c in columns_raw:
        t = c['t_name']
        if t not in columns_by_table:
            columns_by_table[t] = []
        columns_by_table[t].append({
            'column_name': c['c_name'],
            'data_type': c['d_type'],
            'column_key': c['c_key'],
            'is_nullable': c['is_null'],
            'column_default': c['c_default']
        })
        
    # 3. Fetch foreign keys
    fks_raw = fetch_all("""
        SELECT 
            table_name AS t_name, 
            column_name AS c_name, 
            referenced_table_name AS ref_t_name, 
            referenced_column_name AS ref_c_name, 
            constraint_name AS cons_name
        FROM information_schema.key_column_usage
        WHERE table_schema = %s AND referenced_table_name IS NOT NULL
        ORDER BY table_name, column_name;
    """, (db_name,))
    fks = [{
        'table_name': f['t_name'],
        'column_name': f['c_name'],
        'referenced_table_name': f['ref_t_name'],
        'referenced_column_name': f['ref_c_name'],
        'constraint_name': f['cons_name']
    } for f in fks_raw]

    # 4. Fetch unique indexes and constraints to determine exact relational cardinality
    unique_cols_raw = fetch_all("""
        SELECT 
            table_name AS t_name, 
            column_name AS c_name,
            index_name AS idx_name,
            COUNT(*) OVER (PARTITION BY table_name, index_name) AS col_count
        FROM information_schema.statistics
        WHERE table_schema = %s AND non_unique = 0
    """, (db_name,))
    single_col_uniques = {
        (u['t_name'], u['c_name'])
        for u in unique_cols_raw
        if u['col_count'] == 1
    }
    
    return table_names, columns_by_table, fks, single_col_uniques

def build_mermaid_erd(table_names, columns_by_table, fks, single_col_uniques):
    lines = ["erDiagram"]
    
    # Tables and attributes
    for t in table_names:
        lines.append(f"    {t} {{")
        for col in columns_by_table.get(t, []):
            dt = col['data_type'].upper()
            cname = col['column_name']
            key_tag = ""
            if col['column_key'] == 'PRI':
                key_tag = " PK"
            elif any(f['table_name'] == t and f['column_name'] == cname for f in fks):
                key_tag = " FK"
            lines.append(f"        {dt} {cname}{key_tag}")
        lines.append("    }")
        
    # Relationships
    lines.append("")
    for fk in fks:
        parent = fk['referenced_table_name']
        child = fk['table_name']
        col = fk['column_name']
        
        # Check nullability and uniqueness of the child column
        col_info = next((c for c in columns_by_table.get(child, []) if c['column_name'] == col), None)
        is_nullable = (col_info['is_nullable'] == 'YES') if col_info else False
        is_unique = (child, col) in single_col_uniques or (col_info and col_info['column_key'] == 'UNI')
        
        # Determine exact ER cardinality notation
        if is_unique:
            rel = "||--o|" if is_nullable else "||--||"
        else:
            rel = "||--o{" if is_nullable else "||--|{"
            
        lines.append(f"    {parent} {rel} {child} : \"{col}\"")
        
    mmd_content = "\n".join(lines) + "\n"
    with open(MMD_PATH, 'w', encoding='utf-8') as f:
        f.write(mmd_content)
    print(f"Generated live Mermaid ERD: {MMD_PATH}")
    return mmd_content

def render_png(table_names, columns_by_table, fks):
    # Try fetching rendered image from mermaid.ink
    with open(MMD_PATH, 'r', encoding='utf-8') as f:
        mmd_content = f.read()
    
    rendered = False
    try:
        encoded = base64.urlsafe_b64encode(mmd_content.encode('utf-8')).decode('ascii').rstrip('=')
        url = f"https://mermaid.ink/img/{encoded}"
        print("Attempting mermaid.ink render download...")
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=10) as response:
            with open(PNG_PATH, 'wb') as out_f:
                out_f.write(response.read())
        if PNG_PATH.stat().st_size > 1000:
            print(f"Successfully downloaded rendered PNG from mermaid.ink: {PNG_PATH}")
            rendered = True
    except Exception as e:
        print(f"Online mermaid rendering skipped ({e}), generating crisp standalone diagram using Pillow...")

    if not rendered or not PNG_PATH.exists() or PNG_PATH.stat().st_size < 1000:
        # Generate standalone crisp visual layout using Pillow
        W, H = 2600, 1900
        img = Image.new('RGB', (W, H), color='#090d16')
        draw = ImageDraw.Draw(img)

        # Header Banner
        draw.rectangle([(0, 0), (W, 110)], fill='#111827')
        draw.text((60, 25), "SmartPark — Real Relational Database Schema & ER Diagram", fill='#38bdf8')
        draw.text((60, 68), f"MySQL 8.0 Live Introspection | Total Tables: {len(table_names)} | Foreign Key Relations: {len(fks)}", fill='#94a3b8')

        # 4-column layout for 23 tables
        cols = 4
        col_w = 580
        gap_x = 55
        gap_y = 35
        start_x = 60
        start_y = 140

        x = start_x
        y = start_y
        current_col = 0

        for t in table_names:
            cols_list = columns_by_table.get(t, [])
            header_h = 32
            row_h = 18
            box_h = header_h + len(cols_list) * row_h + 12

            if y + box_h > H - 50:
                current_col += 1
                x = start_x + current_col * (col_w + gap_x)
                y = start_y

            # Box background and border
            draw.rectangle([(x, y), (x + col_w, y + box_h)], fill='#1e293b', outline='#3b82f6', width=2)
            # Table Header
            draw.rectangle([(x, y), (x + col_w, y + header_h)], fill='#1d4ed8')
            draw.text((x + 12, y + 8), t.upper(), fill='#ffffff')

            # Rows
            cur_y = y + header_h + 6
            for col in cols_list:
                cname = col['column_name']
                dt = col['data_type']
                key = ""
                key_color = '#94a3b8'
                if col['column_key'] == 'PRI':
                    key = " [PK]"
                    key_color = '#f59e0b'
                elif any(f['table_name'] == t and f['column_name'] == cname for f in fks):
                    key = " [FK]"
                    key_color = '#38bdf8'

                draw.text((x + 14, cur_y), f"{cname}{key}", fill=key_color)
                draw.text((x + col_w - 140, cur_y), dt, fill='#64748b')
                cur_y += row_h

            y += box_h + gap_y

        img.save(PNG_PATH, format='PNG')
        print(f"Generated standalone crisp diagram PNG: {PNG_PATH}")

def render_pdf(table_names, columns_by_table, fks):
    doc = SimpleDocTemplate(
        str(PDF_PATH),
        pagesize=landscape(A4),
        leftMargin=30,
        rightMargin=30,
        topMargin=30,
        bottomMargin=30
    )
    
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'MainTitle',
        parent=styles['Heading1'],
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#1e3a8a')
    )
    subtitle_style = ParagraphStyle(
        'Subtitle',
        parent=styles['Normal'],
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#475569')
    )
    table_head_style = ParagraphStyle(
        'TableHead',
        parent=styles['Heading3'],
        fontSize=11,
        leading=14,
        textColor=colors.HexColor('#1e40af')
    )
    cell_style = ParagraphStyle(
        'Cell',
        parent=styles['Normal'],
        fontSize=8,
        leading=10
    )
    
    story = []
    
    # Page 1: Overview and ERD Graphic
    story.append(Paragraph("SmartPark — Relational Database Specification & ER Diagram", title_style))
    story.append(Paragraph(f"Generated from live MySQL 8.0 schema ({Config.DB_NAME}) | 22 Normalized Entities + Schema Migration Engine", subtitle_style))
    story.append(Spacer(1, 15))
    
    if PNG_PATH.exists():
        story.append(RLImage(str(PNG_PATH), width=780, height=450))
    
    story.append(PageBreak())
    
    # Page 2+: Data Dictionary
    story.append(Paragraph("SmartPark Data Dictionary & Relational Integrity Specifications", title_style))
    story.append(Spacer(1, 10))
    
    for t in table_names:
        story.append(Paragraph(f"Table: <b>{t}</b>", table_head_style))
        table_data = [["Column Name", "Data Type", "Key", "Nullable", "Default"]]
        for col in columns_by_table.get(t, []):
            table_data.append([
                col['column_name'],
                col['data_type'],
                col['column_key'],
                col['is_nullable'],
                str(col['column_default'] or 'NULL')
            ])
            
        col_table = Table(table_data, colWidths=[180, 120, 60, 60, 180])
        col_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e2e8f0')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#0f172a')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd5e1')),
        ]))
        story.append(col_table)
        story.append(Spacer(1, 10))
        
    doc.build(story)
    print(f"Generated final ERD PDF: {PDF_PATH}")

if __name__ == '__main__':
    tables, cols, fks, single_col_uniques = introspect_database()
    build_mermaid_erd(tables, cols, fks, single_col_uniques)
    render_png(tables, cols, fks)
    render_pdf(tables, cols, fks)
    print("ER Diagram assets generation complete!")
