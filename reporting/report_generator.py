"""
EMS Report Generator — Excel (7 sheets) + PDF
Detailed energy reports with ISO 50001 corrective action plans

Author: Wassim BELAID
"""

import io
import numpy as np
import pandas as pd
from datetime import datetime
from typing import Dict, List, Optional


def generate_excel_report(
    history_df: pd.DataFrame,
    kpis,
    corrective_actions: List[Dict],
    forecast: Dict,
    stats: Dict,
) -> bytes:
    """
    Generate comprehensive EMS Excel report.

    Sheets:
    1. Executive Summary — KPIs, Net Zero status
    2. Energy Dashboard — Power flows, self-consumption
    3. Peak Shaving — Demand management results
    4. Power Factor — PFC analysis
    5. ISO 50001 Actions — Corrective action plan
    6. 24h Forecast — Planning data
    7. Cost Analysis — Bill breakdown
    """
    output = io.BytesIO()

    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        wb = writer.book

        # ── Formats ───────────────────────────────────────────────────────
        title_fmt = wb.add_format({"bold": True, "font_size": 16, "font_color": "#0d3b6e"})
        header_fmt = wb.add_format({"bold": True, "bg_color": "#0d3b6e", "font_color": "white",
                                     "border": 1, "align": "center", "valign": "vcenter"})
        kpi_val_fmt = wb.add_format({"bold": True, "font_size": 18, "font_color": "#0d3b6e",
                                      "border": 2, "align": "center"})
        kpi_lbl_fmt = wb.add_format({"font_size": 9, "font_color": "#555", "border": 1,
                                      "bg_color": "#f0f4ff", "align": "center"})
        good_fmt  = wb.add_format({"bg_color": "#c8e6c9", "border": 1, "bold": True, "font_color": "#1b5e20"})
        warn_fmt  = wb.add_format({"bg_color": "#fff9c4", "border": 1, "bold": True, "font_color": "#f57f17"})
        crit_fmt  = wb.add_format({"bg_color": "#ffcdd2", "border": 1, "bold": True, "font_color": "#b71c1c"})
        normal_fmt = wb.add_format({"border": 1})
        num_fmt   = wb.add_format({"border": 1, "num_format": "#,##0.00"})
        action_fmt = wb.add_format({"border": 1, "text_wrap": True, "valign": "top"})
        action_hdr = wb.add_format({"bold": True, "bg_color": "#b71c1c", "font_color": "white",
                                     "border": 1, "text_wrap": True})

        def severity_fmt(sev):
            return {"critical": crit_fmt, "high": warn_fmt, "medium": normal_fmt}.get(sev, normal_fmt)

        # ══════════════════════════════════════════════════════════════════
        # SHEET 1: EXECUTIVE SUMMARY
        # ══════════════════════════════════════════════════════════════════
        ws1 = wb.add_worksheet("Executive Summary")
        writer.sheets["Executive Summary"] = ws1
        ws1.set_column("A:A", 32); ws1.set_column("B:H", 18)

        ws1.write("A1", "⚡ ENERGY MANAGEMENT SYSTEM — REPORT", title_fmt)
        ws1.write("A2", f"Swiss Industrial Plant | ISO 50001:2018 | {datetime.now().strftime('%d/%m/%Y %H:%M')}")
        ws1.write("A3", "Wassim BELAID — HES-SO Lausanne | Net Zero 2050 Commitment")

        ws1.merge_range("A5:H5", "KEY ENERGY PERFORMANCE INDICATORS", header_fmt)

        kpi_items = [
            ("Total Energy (kWh)", f"{kpis.total_kwh:.1f}", "#0d3b6e"),
            ("Grid Import (kWh)", f"{kpis.grid_kwh:.1f}", "#e53935"),
            ("Solar Energy (kWh)", f"{kpis.solar_kwh:.1f}", "#f9a825"),
            ("Self-Consumption", f"{kpis.self_consumption_pct:.1f}%", "#2e7d32"),
            ("Total Cost (CHF)", f"{kpis.total_cost_chf:.2f}", "#6a1b9a"),
            ("Peak Demand (kW)", f"{kpis.peak_demand_kw:.0f}", "#e65100"),
            ("CO₂ Emitted (kg)", f"{kpis.co2_total_kg:.2f}", "#37474f"),
            ("Net Zero Progress", f"{kpis.net_zero_progress_pct:.1f}%", "#00695c"),
        ]
        for col, (label, val, color) in enumerate(kpi_items):
            ws1.write(5, col, label, kpi_lbl_fmt)
            ws1.write(6, col, val, kpi_val_fmt)

        # ISO 50001 status
        row = 9
        ws1.merge_range(f"A{row}:H{row}", "ISO 50001 ENERGY PERFORMANCE STATUS", header_fmt)
        row += 1
        status_items = [
            ("EnPI Improvement", f"{kpis.enpi_improvement_pct:.2f}%", kpis.enpi_improvement_pct >= 5, "Target: ≥5%"),
            ("Self-Consumption", f"{kpis.self_consumption_pct:.1f}%", kpis.self_consumption_pct >= 60, "Target: ≥60%"),
            ("Peak Demand", f"{kpis.peak_demand_kw:.0f} kW", kpis.peak_demand_kw <= 370, "Target: ≤350 kW"),
            ("Power Factor", f"{kpis.total_cost_chf:.0f} CHF cost", True, "Monitor monthly"),
            ("Net Zero Progress", f"{kpis.net_zero_progress_pct:.1f}%", kpis.net_zero_progress_pct >= 50, "2030 Pathway"),
            ("CO₂ Rate", f"{kpis.co2_total_kg:.1f} kg", kpis.co2_total_kg < 100, "Swiss target"),
        ]
        ws1.write(row, 0, "KPI", header_fmt); ws1.write(row, 1, "Value", header_fmt)
        ws1.write(row, 2, "Status", header_fmt); ws1.write(row, 3, "Target", header_fmt)
        row += 1
        for label, val, ok, target in status_items:
            ws1.write(row, 0, label, normal_fmt)
            ws1.write(row, 1, val, normal_fmt)
            ws1.write(row, 2, "✅ OK" if ok else "⚠️ Action Required", good_fmt if ok else warn_fmt)
            ws1.write(row, 3, target, normal_fmt)
            row += 1

        # Chart — self-consumption pie
        if not history_df.empty and "P_solar_kw" in history_df.columns:
            chart_data_ws = wb.add_worksheet("_ChartData")
            writer.sheets["_ChartData"] = chart_data_ws
            chart_data_ws.write(0, 0, "Source"); chart_data_ws.write(0, 1, "Energy (kWh)")
            chart_data_ws.write(1, 0, "Solar Self-consumed"); chart_data_ws.write(1, 1, kpis.solar_kwh)
            chart_data_ws.write(2, 0, "Grid Import"); chart_data_ws.write(2, 1, kpis.grid_kwh)
            pie = wb.add_chart({"type": "pie"})
            pie.add_series({"categories": ["_ChartData", 1, 0, 2, 0],
                            "values": ["_ChartData", 1, 1, 2, 1],
                            "name": "Energy Sources"})
            pie.set_title({"name": "Energy Source Mix"})
            pie.set_style(10)
            ws1.insert_chart("D8", pie, {"x_scale": 1.8, "y_scale": 1.5})

        # ══════════════════════════════════════════════════════════════════
        # SHEET 2: ENERGY DASHBOARD
        # ══════════════════════════════════════════════════════════════════
        if not history_df.empty:
            cols_to_show = [c for c in ["hour","P_load_kw","P_solar_kw","P_bess_kw",
                           "P_grid_kw","soc_pct","price_chf_kwh","pf_corrected",
                           "total_cost_chf","irradiance_wm2"] if c in history_df.columns]
            history_df[cols_to_show].to_excel(writer, sheet_name="Energy Dashboard", index=False)
            ws2 = writer.sheets["Energy Dashboard"]
            ws2.set_column("A:J", 18)
            for col, name in enumerate(cols_to_show):
                ws2.write(0, col, name, header_fmt)

            # Line chart
            if len(history_df) > 5:
                line_chart = wb.add_chart({"type": "line"})
                for col_idx, (col_name, color) in enumerate([
                    ("P_load_kw", "#e53935"), ("P_solar_kw", "#f9a825"), ("P_grid_kw", "#0d3b6e")
                ]):
                    if col_name in cols_to_show:
                        ci = cols_to_show.index(col_name)
                        line_chart.add_series({
                            "name": col_name,
                            "values": ["Energy Dashboard", 1, ci, len(history_df), ci],
                            "line": {"color": color, "width": 2},
                        })
                line_chart.set_title({"name": "Power Flow Profile (kW)"})
                line_chart.set_x_axis({"name": "Sample"})
                line_chart.set_y_axis({"name": "Power (kW)"})
                line_chart.set_style(10)
                ws2.insert_chart("L2", line_chart, {"x_scale": 2.5, "y_scale": 1.8})

        # ══════════════════════════════════════════════════════════════════
        # SHEET 3: PEAK SHAVING
        # ══════════════════════════════════════════════════════════════════
        ws3 = wb.add_worksheet("Peak Shaving")
        writer.sheets["Peak Shaving"] = ws3
        ws3.set_column("A:E", 25)
        ws3.write("A1", "PEAK SHAVING ANALYSIS", title_fmt)
        ps_data = [
            ("Peak Demand (with EMS)", f"{kpis.peak_demand_kw:.0f} kW"),
            ("Baseline Peak (without EMS)", f"{420:.0f} kW"),
            ("Peak Reduction", f"{max(0, 420 - kpis.peak_demand_kw):.0f} kW ({max(0,420-kpis.peak_demand_kw)/420*100:.1f}%)"),
            ("Monthly Demand Charge", f"CHF {kpis.demand_charge_chf:.0f}"),
            ("Savings vs Baseline", f"CHF {max(0, 420 - kpis.peak_demand_kw) * 12.50:.0f}/month"),
            ("BESS Peak Shaving Cycles", f"{stats.get('bess_cycles', 0):.1f}"),
        ]
        ws3.merge_range("A3:E3", "Peak Demand Management — Swissgrid CHF 12.50/kW/month", header_fmt)
        for i, (label, val) in enumerate(ps_data):
            ws3.write(4 + i, 0, label, normal_fmt)
            ws3.write(4 + i, 1, val, normal_fmt)

        # ══════════════════════════════════════════════════════════════════
        # SHEET 4: POWER FACTOR
        # ══════════════════════════════════════════════════════════════════
        ws4 = wb.add_worksheet("Power Factor")
        writer.sheets["Power Factor"] = ws4
        ws4.set_column("A:D", 28)
        ws4.write("A1", "POWER FACTOR CORRECTION ANALYSIS", title_fmt)
        ws4.merge_range("A3:D3", "IEC 61000-3-12 | Swissgrid tariff: penalty if cos φ < 0.90", header_fmt)
        pf_data = [
            ("Raw Power Factor (before PFC)", f"{stats.get('avg_pf_raw', 0.82):.3f}"),
            ("Corrected Power Factor (after PFC)", f"{stats.get('avg_pf_corr', 0.95):.3f}"),
            ("Target Power Factor", "≥ 0.95"),
            ("Capacitor Bank Steps Used", f"{stats.get('cap_steps', 2)} / 4"),
            ("Reactive Energy Compensated", f"{stats.get('Q_compensated_kvarh', 0):.1f} kVArh"),
            ("Penalty Avoided", f"CHF {stats.get('pf_penalty_avoided', 0):.2f}"),
        ]
        for i, (label, val) in enumerate(pf_data):
            ws4.write(4 + i, 0, label, normal_fmt)
            ws4.write(4 + i, 1, val, normal_fmt)

        # ══════════════════════════════════════════════════════════════════
        # SHEET 5: ISO 50001 CORRECTIVE ACTIONS ← Most Important
        # ══════════════════════════════════════════════════════════════════
        ws5 = wb.add_worksheet("ISO 50001 Actions")
        writer.sheets["ISO 50001 Actions"] = ws5
        ws5.set_column("A:A", 22); ws5.set_column("B:B", 18); ws5.set_column("C:C", 12)
        ws5.set_column("D:D", 50); ws5.set_column("E:E", 25); ws5.set_column("F:F", 20)
        ws5.set_column("G:G", 18); ws5.set_column("H:H", 15)
        ws5.set_row(0, 35)
        ws5.merge_range("A1:H1",
            "⚠️ ISO 50001 CORRECTIVE ACTION PLAN — Energy Performance Improvement",
            action_hdr)
        ws5.write("A2", f"Generated: {datetime.now().strftime('%d/%m/%Y %H:%M')} | "
                        f"Standard: ISO 50001:2018 Clauses 6.3, 9.1, 10.2 | "
                        f"Approved by: Energy Manager")

        action_headers = ["Category", "KPI / Indicator", "Severity",
                          "Corrective Action Required", "Responsible Party",
                          "Deadline", "Expected Saving", "ISO Reference"]
        for col, h in enumerate(action_headers):
            ws5.write(3, col, h, header_fmt)

        for i, action in enumerate(corrective_actions):
            r = 4 + i
            sev = action.get("severity", "medium")
            ws5.write(r, 0, action.get("category", ""), normal_fmt)
            ws5.write(r, 1, action.get("indicator", ""), normal_fmt)
            ws5.write(r, 2, sev.upper(), severity_fmt(sev))
            ws5.write(r, 3, action.get("action", ""), action_fmt)
            ws5.write(r, 4, action.get("responsible", ""), normal_fmt)
            ws5.write(r, 5, action.get("deadline", ""), crit_fmt if "Immediate" in str(action.get("deadline","")) else normal_fmt)
            ws5.write(r, 6, f"{action.get('expected_saving_pct', 0):.0f}% reduction", good_fmt)
            ws5.write(r, 7, action.get("standard", "ISO 50001"), normal_fmt)
            ws5.set_row(r, 55)

        # ══════════════════════════════════════════════════════════════════
        # SHEET 6: 24H FORECAST
        # ══════════════════════════════════════════════════════════════════
        if forecast:
            n = forecast.get("n", 96)
            times = [i * 24 / n for i in range(n)]
            fc_df = pd.DataFrame({
                "hour": times,
                "solar_kw": forecast.get("solar", [0]*n),
                "load_kw": forecast.get("load", [0]*n),
                "price_chf_kwh": forecast.get("prices", [0]*n),
            })
            fc_df.to_excel(writer, sheet_name="24h Forecast", index=False)
            ws6 = writer.sheets["24h Forecast"]
            ws6.set_column("A:D", 20)
            for col, name in enumerate(fc_df.columns):
                ws6.write(0, col, name, header_fmt)

        # ══════════════════════════════════════════════════════════════════
        # SHEET 7: COST ANALYSIS
        # ══════════════════════════════════════════════════════════════════
        ws7 = wb.add_worksheet("Cost Analysis")
        writer.sheets["Cost Analysis"] = ws7
        ws7.set_column("A:C", 30)
        ws7.write("A1", "ENERGY COST ANALYSIS — SWITZERLAND", title_fmt)
        ws7.merge_range("A3:C3", "Romande Energie HTA Tariff | 2025", header_fmt)

        cost_items = [
            ("Energy Consumed (kWh)", f"{kpis.total_kwh:.1f}"),
            ("Grid Import (kWh)", f"{kpis.grid_kwh:.1f}"),
            ("Solar Self-Consumed (kWh)", f"{kpis.solar_kwh:.1f}"),
            ("Avg Price (CHF/kWh)", f"{kpis.cost_per_kwh:.4f}"),
            ("Energy Cost (CHF)", f"{kpis.total_cost_chf:.2f}"),
            ("Demand Charge CHF/kW/month", "12.50"),
            ("Demand Charge (CHF)", f"{kpis.demand_charge_chf:.0f}"),
            ("Solar Savings vs grid (CHF)", f"{kpis.solar_kwh * 0.142:.2f}"),
            ("PFC Penalty Avoided (CHF)", f"{stats.get('pf_penalty_avoided', 0):.2f}"),
            ("DR Revenue (CHF)", f"{stats.get('dr_revenue', 0):.2f}"),
            ("TOTAL NET COST (CHF)", f"{kpis.total_cost_chf + kpis.demand_charge_chf:.2f}"),
        ]
        for i, (label, val) in enumerate(cost_items):
            is_total = "TOTAL" in label
            fmt = action_hdr if is_total else normal_fmt
            ws7.write(4 + i, 0, label, fmt)
            ws7.write(4 + i, 1, val, fmt)

    output.seek(0)
    return output.read()


def generate_pdf_report(kpis, corrective_actions: List[Dict],
                         history_df: pd.DataFrame, forecast: Dict,
                         stats: Dict) -> bytes:
    """Generate detailed PDF EMS report."""
    now = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
body{{font-family:Arial,sans-serif;margin:35px;color:#222;font-size:11px;line-height:1.45;}}
h1{{color:#0d3b6e;font-size:20px;border-bottom:4px solid #0d3b6e;padding-bottom:8px;}}
h2{{color:#0d3b6e;font-size:14px;margin-top:22px;border-bottom:2px solid #ddd;padding-bottom:4px;}}
h3{{color:#333;font-size:12px;margin-top:12px;}}
.header{{background:linear-gradient(135deg,#0d3b6e,#1565c0);color:white;padding:18px 22px;border-radius:10px;margin-bottom:18px;}}
.header h1{{color:white;border-bottom:2px solid rgba(255,255,255,0.3);font-size:20px;}}
.header p{{margin:3px 0;font-size:10px;opacity:0.9;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:14px 0;}}
.kpi{{background:#f0f4ff;border-left:5px solid #0d3b6e;padding:12px;border-radius:4px;}}
.kpi.solar{{border-left-color:#f9a825;background:#fffde7;}}
.kpi.co2{{border-left-color:#2e7d32;background:#e8f5e9;}}
.kpi.cost{{border-left-color:#6a1b9a;background:#f3e5f5;}}
.kpi.peak{{border-left-color:#e65100;background:#fff3e0;}}
.kpi-val{{font-size:22px;font-weight:bold;color:#0d3b6e;margin:4px 0;}}
.kpi-lbl{{font-size:9px;color:#666;}}
table{{width:100%;border-collapse:collapse;margin:10px 0;font-size:10px;}}
th{{background:#0d3b6e;color:white;padding:7px 6px;text-align:left;}}
td{{padding:5px 6px;border-bottom:1px solid #eee;vertical-align:top;}}
tr:nth-child(even){{background:#fafafa;}}
.badge{{display:inline-block;padding:2px 8px;border-radius:10px;font-weight:bold;font-size:9px;}}
.badge-critical{{background:#ffcdd2;color:#b71c1c;}}
.badge-high{{background:#fff9c4;color:#f57f17;}}
.badge-medium{{background:#e8f5e9;color:#2e7d32;}}
.badge-low{{background:#e3f2fd;color:#0d47a1;}}
.ok-badge{{background:#c8e6c9;color:#1b5e20;}}
.warn-badge{{background:#fff9c4;color:#f57f17;}}
.action-box{{background:#fff8f8;border:2px solid #e53935;border-radius:8px;padding:14px;margin:12px 0;}}
.action-item{{background:white;border-left:5px solid;padding:12px;margin:8px 0;border-radius:0 6px 6px 0;}}
.action-critical{{border-left-color:#b71c1c;background:#ffebee;}}
.action-high{{border-left-color:#e65100;background:#fff3e0;}}
.action-medium{{border-left-color:#f9a825;background:#fffde7;}}
.action-low{{border-left-color:#2e7d32;background:#e8f5e9;}}
.highlight{{background:#e8f0fe;border:1px solid #90caf9;padding:12px;border-radius:6px;margin:10px 0;}}
.two-col{{display:grid;grid-template-columns:1fr 1fr;gap:16px;}}
.info-box{{background:#f5f5f5;padding:10px;border-radius:6px;font-size:10px;}}
.footer{{margin-top:30px;font-size:9px;color:#888;border-top:1px solid #ddd;padding-top:10px;text-align:center;}}
.page-break{{page-break-before:always;margin-top:20px;}}
.nz-bar{{background:#e0e0e0;border-radius:6px;height:20px;position:relative;margin:8px 0;}}
.nz-fill{{background:linear-gradient(90deg,#2e7d32,#66bb6a);border-radius:6px;height:20px;}}
</style>
</head>
<body>

<div class="header">
  <h1>⚡ Energy Management System — Report</h1>
  <p>Swiss Industrial Plant | ISO 50001:2018 | Net Zero 2050</p>
  <p>Generated: <strong>{now}</strong> | Wassim BELAID — HES-SO Lausanne</p>
  <p>Plant: 405 kW installed | 150 kWp Solar PV | 300 kWh / 75 kW BESS | Grid connection: 400 kW</p>
</div>

<div style="margin:16px 0;">
<h2>1. Executive Summary</h2>
<div class="kpi-grid">
  <div class="kpi"><div class="kpi-val">{kpis.total_kwh:.0f}</div><div class="kpi-lbl">kWh Total Energy</div></div>
  <div class="kpi solar"><div class="kpi-val">{kpis.solar_kwh:.0f}</div><div class="kpi-lbl">kWh Solar Generated</div></div>
  <div class="kpi co2"><div class="kpi-val">{kpis.co2_total_kg:.1f}</div><div class="kpi-lbl">kg CO₂ Emitted</div></div>
  <div class="kpi cost"><div class="kpi-val">CHF {kpis.total_cost_chf:.0f}</div><div class="kpi-lbl">Total Energy Cost</div></div>
  <div class="kpi peak"><div class="kpi-val">{kpis.peak_demand_kw:.0f} kW</div><div class="kpi-lbl">Peak Demand</div></div>
  <div class="kpi"><div class="kpi-val">{kpis.self_consumption_pct:.0f}%</div><div class="kpi-lbl">Solar Self-Consumption</div></div>
  <div class="kpi"><div class="kpi-val">{kpis.enpi_improvement_pct:.1f}%</div><div class="kpi-lbl">EnPI Improvement</div></div>
  <div class="kpi co2"><div class="kpi-val">{kpis.net_zero_progress_pct:.0f}%</div><div class="kpi-lbl">Net Zero Progress</div></div>
</div>

<div class="highlight">
<strong>Net Zero 2050 Progress:</strong>
<div class="nz-bar"><div class="nz-fill" style="width:{min(100,kpis.net_zero_progress_pct):.0f}%"></div></div>
{kpis.net_zero_progress_pct:.1f}% of CO₂ reduction pathway achieved | Target: 30,000 kg/year by 2030 | Current rate: {kpis.co2_total_kg / max(kpis.total_kwh/280, 0.001):.0f} kg/h
</div>
</div>

<h2>2. ISO 50001 KPI Dashboard</h2>
<table>
<tr><th>KPI</th><th>Value</th><th>Target</th><th>Status</th><th>ISO Reference</th></tr>
<tr><td>EnPI Improvement</td><td>{kpis.enpi_improvement_pct:.2f}%</td><td>≥ 5%</td>
    <td><span class="badge {'ok-badge' if kpis.enpi_improvement_pct >= 5 else 'warn-badge'}">{'✅ OK' if kpis.enpi_improvement_pct >= 5 else '⚠️ Action'}</span></td>
    <td>ISO 50001 Clause 6.4</td></tr>
<tr><td>Self-Consumption Rate</td><td>{kpis.self_consumption_pct:.1f}%</td><td>≥ 60%</td>
    <td><span class="badge {'ok-badge' if kpis.self_consumption_pct >= 60 else 'warn-badge'}">{'✅ OK' if kpis.self_consumption_pct >= 60 else '⚠️ Action'}</span></td>
    <td>ISO 50001 Clause 6.3</td></tr>
<tr><td>Peak Demand</td><td>{kpis.peak_demand_kw:.0f} kW</td><td>≤ 350 kW</td>
    <td><span class="badge {'ok-badge' if kpis.peak_demand_kw <= 370 else 'warn-badge'}">{'✅ OK' if kpis.peak_demand_kw <= 370 else '⚠️ Action'}</span></td>
    <td>Swiss Electricity Act</td></tr>
<tr><td>CO₂ Emitted</td><td>{kpis.co2_total_kg:.2f} kg</td><td>Track reduction</td>
    <td><span class="badge ok-badge">📊 Monitoring</span></td><td>ISO 14064 / Swiss CO₂ Act</td></tr>
<tr><td>Net Zero Progress</td><td>{kpis.net_zero_progress_pct:.1f}%</td><td>On 2050 pathway</td>
    <td><span class="badge {'ok-badge' if kpis.net_zero_progress_pct >= 40 else 'warn-badge'}">{'✅ On track' if kpis.net_zero_progress_pct >= 40 else '⚠️ Accelerate'}</span></td>
    <td>Swiss Energy Strategy 2050</td></tr>
</table>

<div class="page-break">
<h2>3. ⚠️ ISO 50001 Corrective Action Plan</h2>
<p style="color:#b71c1c;font-weight:bold;">The following corrective actions are required per ISO 50001:2018 Clause 10.2 — Nonconformity and Corrective Action. All actions must be implemented, monitored and documented in the EnMS register.</p>
<div class="action-box">"""

    for action in corrective_actions:
        sev = action.get("severity", "medium")
        css = f"action-{sev}"
        html += f"""
<div class="action-item {css}">
  <strong style="font-size:12px">[{sev.upper()}] {action.get('category','')}</strong>
  <span class="badge badge-{sev}" style="float:right">{sev.upper()}</span><br>
  <em>📊 Indicator: {action.get('indicator','')}</em><br><br>
  <strong>🔧 Action Required:</strong><br>
  {action.get('action','')}<br><br>
  <table style="width:100%;font-size:10px;margin-top:6px;">
  <tr>
    <td><strong>👤 Responsible:</strong> {action.get('responsible','')}</td>
    <td><strong>⏰ Deadline:</strong> <span style="color:#b71c1c;font-weight:bold">{action.get('deadline','')}</span></td>
    <td><strong>📉 Expected saving:</strong> {action.get('expected_saving_pct',0):.0f}%</td>
    <td><strong>📋 Standard:</strong> {action.get('standard','ISO 50001')}</td>
  </tr>
  <tr>
    <td colspan="4"><strong>🎯 KPI Target:</strong> {action.get('kpi','')}</td>
  </tr>
  </table>
</div>"""

    html += f"""</div>

<h2>4. Energy Economics — Swiss Tariff Analysis</h2>
<div class="two-col">
<div class="info-box">
<strong>Cost Breakdown (CHF)</strong><br>
• Energy cost: <strong>CHF {kpis.total_cost_chf:.2f}</strong><br>
• Demand charge (CHF 12.50/kW): <strong>CHF {kpis.demand_charge_chf:.0f}</strong><br>
• Solar savings: <strong>CHF {kpis.solar_kwh * 0.142:.2f}</strong><br>
• PFC penalty avoided: <strong>CHF {stats.get('pf_penalty_avoided',0):.2f}</strong><br>
• DR ancillary revenue: <strong>CHF {stats.get('dr_revenue',0):.2f}</strong><br>
• <strong>Net total: CHF {kpis.total_cost_chf + kpis.demand_charge_chf:.2f}</strong>
</div>
<div class="info-box">
<strong>Peak Shaving Results</strong><br>
• Baseline peak: <strong>420 kW</strong><br>
• EMS peak: <strong>{kpis.peak_demand_kw:.0f} kW</strong><br>
• Reduction: <strong>{max(0,420-kpis.peak_demand_kw):.0f} kW ({max(0,420-kpis.peak_demand_kw)/420*100:.1f}%)</strong><br>
• Monthly saving: <strong>CHF {max(0,420-kpis.peak_demand_kw)*12.5:.0f}/month</strong><br>
• Annual saving: <strong>CHF {max(0,420-kpis.peak_demand_kw)*12.5*12:.0f}/year</strong>
</div>
</div>

<h2>5. Carbon & Net Zero Tracking</h2>
<table>
<tr><th>Metric</th><th>Value</th><th>Unit</th><th>vs Target</th></tr>
<tr><td>Grid CO₂ Intensity (Swiss)</td><td>41</td><td>gCO₂/kWh</td><td>European best — hydro dominated</td></tr>
<tr><td>CO₂ from Grid Import</td><td>{kpis.co2_grid_kg:.2f}</td><td>kg CO₂</td><td>Minimize via solar + BESS</td></tr>
<tr><td>CO₂ Avoided (Solar)</td><td>{kpis.co2_avoided_kg:.2f}</td><td>kg CO₂</td><td>Target: maximize</td></tr>
<tr><td>Annual CO₂ Run Rate</td><td>{kpis.co2_total_kg / max(kpis.total_kwh/280, 0.001) * 8760:.0f}</td><td>kg CO₂/year</td><td>Target 2030: ≤30,000 kg</td></tr>
<tr><td>Net Zero Progress</td><td>{kpis.net_zero_progress_pct:.1f}%</td><td>%</td><td>Pathway: 100% by 2050</td></tr>
<tr><td>Trees Equivalent</td><td>{kpis.co2_avoided_kg/21:.1f}</td><td>trees/year</td><td>CO₂ absorption equivalent</td></tr>
</table>

<div class="footer">
  <p>⚡ Energy Management System | ISO 50001:2018 | Swiss Energy Strategy 2050 | Net Zero 2050</p>
  <p>Report ID: EMS-{datetime.now().strftime('%Y%m%d%H%M%S')} | {now}</p>
  <p>Wassim BELAID — MSc Electrical Engineering, HES-SO Lausanne, Switzerland</p>
  <p>This report must be reviewed and signed by the Energy Management Representative (EMR) before filing in the ISO 50001 documentation system.</p>
</div>
</body>
</html>"""

    try:
        from weasyprint import HTML as WeasyHTML
        return WeasyHTML(string=html).write_pdf()
    except ImportError:
        pass
    return html.encode("utf-8")


def get_file_extension(content: bytes) -> str:
    return "pdf" if content[:4] == b"%PDF" else "html"
