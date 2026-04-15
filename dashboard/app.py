"""
EMS Dashboard — Energy Management System
ISO 50001 | Peak Shaving | PFC | Demand Response | Net Zero
Author: Wassim BELAID
Run: streamlit run dashboard/app.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
from streamlit_autorefresh import st_autorefresh
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
import pandas as pd
import numpy as np
from datetime import datetime

from simulation.ems_sim import EMSSimulator
from ems.control.controllers import DemandResponseSignal
from reporting.report_generator import generate_excel_report, generate_pdf_report, get_file_extension

st.set_page_config(page_title="EMS — Energy Management", page_icon="⚡", layout="wide")
st_autorefresh(interval=1000, key="ems_refresh")

st.markdown("""<style>
.kpi{background:#0a1628;border-radius:10px;padding:14px;border:1px solid #1a2e50;text-align:center;margin:4px 0;}
.action-critical{background:#1a0000;border-left:5px solid #ff0000;padding:12px;border-radius:0 8px 8px 0;margin:6px 0;}
.action-high{background:#1a0d00;border-left:5px solid #ff6600;padding:12px;border-radius:0 8px 8px 0;margin:6px 0;}
.action-medium{background:#1a1a00;border-left:5px solid #ffcc00;padding:12px;border-radius:0 8px 8px 0;margin:6px 0;}
.action-low{background:#001a08;border-left:5px solid #00cc66;padding:12px;border-radius:0 8px 8px 0;margin:6px 0;}
.nz-bar{background:#1a2840;border-radius:6px;height:24px;position:relative;overflow:hidden;margin:8px 0;}
.status-ok{color:#00cc66;font-weight:bold;}
.status-warn{color:#ff8c00;font-weight:bold;}
</style>""", unsafe_allow_html=True)

if "ems_init" not in st.session_state:
    st.session_state.sim = EMSSimulator(month=6)
    st.session_state.tick = 0
    st.session_state.ems_init = True

sim = st.session_state.sim
st.session_state.tick += 1
for _ in range(3):
    state = sim.step()

kpis = sim.kpis
hist_df = sim.get_history_df(400)
actions = sim.corrective_actions
forecast = sim.forecast

# SIDEBAR
with st.sidebar:
    st.markdown("## ⚡ EMS Dashboard")
    st.caption("ISO 50001 | Net Zero 2050 | Swissgrid")
    st.divider()

    st.subheader("🎛️ Controls")
    month = st.selectbox("Month", list(range(1, 13)),
        index=5, format_func=lambda m: ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][m-1])
    if st.button("🔄 Reset", use_container_width=True):
        st.session_state.sim = EMSSimulator(month=month)
        st.rerun()

    st.divider()
    st.subheader("📡 Demand Response")
    dr_signal = st.selectbox("Grid Signal", ["normal","alert","emergency","restore"])
    dr_kw = st.slider("Reduction target (kW)", 0, 150, 50)
    if st.button("Send Signal", use_container_width=True, type="secondary"):
        sig_map = {"normal": DemandResponseSignal.NORMAL,
                   "alert": DemandResponseSignal.ALERT,
                   "emergency": DemandResponseSignal.EMERGENCY,
                   "restore": DemandResponseSignal.RESTORE}
        sim.dr_ctrl.receive_signal(sig_map[dr_signal], dr_kw)
        st.toast(f"DR signal sent: {dr_signal}", icon="📡")

    st.divider()
    st.subheader("📊 Quick KPIs")
    st.markdown(f"""
- Energy: **{kpis.total_kwh:.1f} kWh**
- Cost: **CHF {kpis.total_cost_chf:.2f}**
- Solar: **{kpis.solar_kwh:.1f} kWh** ({kpis.self_consumption_pct:.0f}% SC)
- CO₂: **{kpis.co2_total_kg:.2f} kg**
- Peak: **{kpis.peak_demand_kw:.0f} kW**
- Net Zero: **{kpis.net_zero_progress_pct:.0f}%**
    """)

    st.divider()
    st.subheader("📥 Download Reports")
    stats = {
        "avg_pf_raw": float(hist_df["pf_raw"].mean()) if "pf_raw" in hist_df.columns and len(hist_df) > 0 else 0.82,
        "avg_pf_corr": float(hist_df["pf_corrected"].mean()) if "pf_corrected" in hist_df.columns and len(hist_df) > 0 else 0.95,
        "bess_cycles": sim.bess._cycles,
        "Q_compensated_kvarh": float(hist_df["Q_cap_kvar"].sum() / 60) if "Q_cap_kvar" in hist_df.columns and len(hist_df) > 0 else 0,
        "pf_penalty_avoided": sim.pfc_ctrl._penalty_eur,
        "dr_revenue": sim.dr_ctrl._revenue_eur,
        "cap_steps": int(hist_df["Q_cap_kvar"].apply(lambda x: 1 if x > 0 else 0).mean() * 4) if "Q_cap_kvar" in hist_df.columns and len(hist_df) > 0 else 2,
    }

    try:
        excel_bytes = generate_excel_report(hist_df, kpis, actions, forecast, stats)
        st.download_button("📊 Download Excel (7 sheets)", excel_bytes,
            file_name=f"ems_report_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True, type="primary")
    except Exception as e:
        st.error(f"Excel: {e}")

    try:
        pdf_content = generate_pdf_report(kpis, actions, hist_df, forecast, stats)
        ext = get_file_extension(pdf_content)
        st.download_button(f"📄 Download {'PDF' if ext=='pdf' else 'HTML'} Report",
            pdf_content,
            file_name=f"ems_report_{datetime.now().strftime('%Y%m%d_%H%M')}.{ext}",
            mime="application/pdf" if ext=="pdf" else "text/html",
            use_container_width=True)
    except Exception as e:
        st.error(f"PDF: {e}")

# HEADER
st.markdown("## ⚡ Energy Management System — Swiss Industrial Plant")
st.caption(f"ISO 50001:2018 | Net Zero 2050 | Peak Shaving | PFC | Demand Response | Tick #{st.session_state.tick}")

# ALERTS
if state.get("monthly_peak_kw", 0) > 370:
    st.error(f"🚨 PEAK DEMAND ALERT: {state['monthly_peak_kw']:.0f} kW > 350 kW target — Activating peak shaving")
if not state.get("pf_ok", True):
    st.warning(f"⚠️ POWER FACTOR LOW: {state.get('pf_corrected',0):.3f} < 0.90 — Penalty risk!")
if state.get("dr_signal") == "emergency":
    st.error("📡 DEMAND RESPONSE EMERGENCY — Load curtailment active")

# KPI ROW
k1,k2,k3,k4,k5,k6,k7,k8 = st.columns(8)
sc_color = "#00cc66" if kpis.self_consumption_pct >= 60 else "#ff8c00"
pf_color = "#00cc66" if state.get("pf_corrected",0) >= 0.90 else "#ff3333"
peak_color = "#ff3333" if state.get("monthly_peak_kw",0) > 370 else "#00cc66"
nz_color = "#00cc66" if kpis.net_zero_progress_pct >= 40 else "#ff8c00"

for col,label,val,color in [
    (k1,"Load",f"{state.get('P_load_kw',0):.0f} kW","#2196F3"),
    (k2,"Solar",f"{state.get('P_solar_kw',0):.0f} kW","#FFD700"),
    (k3,"BESS",f"{state.get('P_bess_kw',0):+.0f} kW","#9C27B0"),
    (k4,"Grid",f"{state.get('P_grid_kw',0):.0f} kW","#ff4444"),
    (k5,"SoC",f"{state.get('soc_pct',0):.0f}%","#00bcd4"),
    (k6,"PF",f"{state.get('pf_corrected',0):.3f}",pf_color),
    (k7,"Peak",f"{state.get('monthly_peak_kw',0):.0f} kW",peak_color),
    (k8,"Net Zero",f"{kpis.net_zero_progress_pct:.0f}%",nz_color),
]:
    col.markdown(f'<div class="kpi"><p style="color:#aaa;font-size:10px">{label}</p><h3 style="color:{color};margin:4px 0">{val}</h3></div>', unsafe_allow_html=True)

st.divider()

tab1,tab2,tab3,tab4,tab5,tab6 = st.tabs([
    "📊 Power Flow","🔋 BESS & Solar","⚡ Peak Shaving & PFC",
    "🌱 Net Zero / ISO 50001","⚠️ Actions","📅 24h Forecast"
])

with tab1:
    col_l, col_r = st.columns([3,1])
    with col_l:
        if not hist_df.empty and len(hist_df) > 5:
            fig = go.Figure()
            for col_n,color,name in [
                ("P_load_kw","#2196F3","Load"),("P_solar_kw","#FFD700","Solar PV"),
                ("P_grid_kw","#ff4444","Grid Import"),("P_bess_kw","#9C27B0","BESS"),
            ]:
                if col_n in hist_df.columns:
                    fig.add_trace(go.Scatter(y=hist_df[col_n].values, mode="lines",
                        line=dict(color=color, width=2), name=name,
                        fill="tozeroy" if col_n=="P_solar_kw" else None,
                        fillcolor="rgba(255,215,0,0.15)" if col_n=="P_solar_kw" else None))
            fig.add_hline(y=350, line_dash="dash", line_color="orange", annotation_text="Peak target 350kW")
            fig.add_hline(y=400, line_dash="dash", line_color="red", annotation_text="Grid limit 400kW")
            fig.update_layout(template="plotly_dark", height=320,
                margin=dict(l=0,r=0,t=10,b=0), yaxis_title="Power (kW)", title="Site Power Profile")
            st.plotly_chart(fig, use_container_width=True)

        # Load breakdown
        if not hist_df.empty and len(hist_df) > 3:
            fig2 = make_subplots(rows=1, cols=2,
                subplot_titles=["Price & Charge Signal", "Cost & CO₂ Cumulative"])
            if "price_chf_kwh" in hist_df.columns:
                fig2.add_trace(go.Scatter(y=hist_df["price_chf_kwh"].values, mode="lines",
                    line=dict(color="#9C27B0", width=2), name="Price (CHF/kWh)"), row=1, col=1)
            if "charge_signal" in hist_df.columns:
                fig2.add_trace(go.Scatter(y=hist_df["charge_signal"].values, mode="lines",
                    line=dict(color="#00cc66", width=2), name="Charge Signal"), row=1, col=1)
            if "total_cost_chf" in hist_df.columns:
                fig2.add_trace(go.Scatter(y=hist_df["total_cost_chf"].values, mode="lines",
                    line=dict(color="#ff8c00", width=2), name="Cost (CHF)"), row=1, col=2)
            if "total_co2_kg" in hist_df.columns:
                fig2.add_trace(go.Scatter(y=hist_df["total_co2_kg"].values, mode="lines",
                    line=dict(color="#aaa", width=2), name="CO₂ (kg)"), row=1, col=2)
            fig2.update_layout(template="plotly_dark", height=220, margin=dict(l=0,r=0,t=30,b=0))
            st.plotly_chart(fig2, use_container_width=True)

    with col_r:
        # Energy mix pie
        pw = {"Load":max(0,state.get("P_load_kw",0)),"Solar":max(0,state.get("P_solar_kw",0)),
              "BESS":max(0,-state.get("P_bess_kw",0)),"Grid":max(0,state.get("P_grid_kw",0))}
        pw = {k:v for k,v in pw.items() if v > 0.5}
        if pw:
            fig3 = go.Figure(go.Pie(labels=list(pw.keys()), values=list(pw.values()), hole=0.4,
                marker_colors=["#2196F3","#FFD700","#9C27B0","#ff4444"]))
            fig3.update_layout(template="plotly_dark", height=220,
                margin=dict(l=0,r=0,t=10,b=0), title="Power Mix")
            st.plotly_chart(fig3, use_container_width=True)
        st.markdown(f"""**Economics**
- Total cost: **CHF {kpis.total_cost_chf:.2f}**
- Demand charge: **CHF {kpis.demand_charge_chf:.0f}**
- Solar saving: **CHF {kpis.solar_kwh*0.142:.2f}**
- CO₂: **{kpis.co2_total_kg:.2f} kg**
- Price now: **CHF {state.get('price_chf_kwh',0):.4f}/kWh**
- Signal: **{state.get('charge_signal',0):.2f}** (1=cheap)
        """)

with tab2:
    col_b1, col_b2 = st.columns([2,1])
    with col_b1:
        if not hist_df.empty and len(hist_df) > 5:
            fig_bs = make_subplots(rows=2, cols=2,
                subplot_titles=["Battery Power (kW)","SoC (%)","Solar Power (kW)","Irradiance (W/m²)"],
                vertical_spacing=0.15)
            for col_n,row,col,color in [
                ("P_bess_kw",1,1,"#9C27B0"),("soc_pct",1,2,"#00bcd4"),
                ("P_solar_kw",2,1,"#FFD700"),("irradiance_wm2",2,2,"#FF9800"),
            ]:
                if col_n in hist_df.columns:
                    if col_n == "P_bess_kw":
                        bv = hist_df[col_n].values
                        fig_bs.add_trace(go.Bar(y=bv, marker_color=["#00cc66" if v>0 else "#ff4444" for v in bv], showlegend=False), row=row, col=col)
                    else:
                        fig_bs.add_trace(go.Scatter(y=hist_df[col_n].values, mode="lines",
                            line=dict(color=color,width=2), showlegend=False), row=row, col=col)
            fig_bs.add_hline(y=95, line_dash="dash", line_color="orange", row=1, col=2)
            fig_bs.add_hline(y=10, line_dash="dash", line_color="red", row=1, col=2)
            fig_bs.add_hline(y=150, line_dash="dash", line_color="#FFD700", row=2, col=1)
            fig_bs.update_layout(template="plotly_dark", height=420, margin=dict(l=0,r=0,t=30,b=0))
            st.plotly_chart(fig_bs, use_container_width=True)
    with col_b2:
        soc = state.get("soc_pct", 60)
        sc = "#ff3333" if soc < 20 else ("#ff8c00" if soc < 40 else "#00cc66")
        fig_g = go.Figure(go.Indicator(
            mode="gauge+number", value=soc,
            gauge={"axis":{"range":[0,100]},"bar":{"color":sc},
                   "steps":[{"range":[0,10],"color":"#3d0000"},{"range":[10,20],"color":"#3d1500"},
                             {"range":[20,95],"color":"#001a08"},{"range":[95,100],"color":"#3d2200"}],
                   "threshold":{"line":{"color":"white","width":2},"value":15}},
            number={"suffix":"%","font":{"color":sc}},
            title={"text":"Battery SoC","font":{"color":"#aaa"}}))
        fig_g.update_layout(template="plotly_dark", height=220, margin=dict(l=10,r=10,t=30,b=10))
        st.plotly_chart(fig_g, use_container_width=True)
        st.markdown(f"""**BESS: `{state.get('bess_status','idle').upper()}`**
- Power: **{state.get('P_bess_kw',0):+.1f} kW**
- SoC: **{soc:.1f}%**
- Stored: **{sim.bess.soc * 300:.0f} / 300 kWh**
- Cycles: **{sim.bess._cycles:.2f}**

**Solar PV (150 kWp)**
- Power: **{state.get('P_solar_kw',0):.1f} kW**
- Irradiance: **{state.get('irradiance_wm2',0):.0f} W/m²**
- Energy: **{kpis.solar_kwh:.2f} kWh**
- Self-consump: **{kpis.self_consumption_pct:.0f}%**
        """)

with tab3:
    st.subheader("⚡ Peak Shaving & Power Factor Correction")
    c1,c2,c3,c4 = st.columns(4)
    c1.metric("15-min Demand", f"{state.get('demand_15min_kw',0):.0f} kW")
    c2.metric("Monthly Peak", f"{state.get('monthly_peak_kw',0):.0f} kW")
    c3.metric("PF Corrected", f"{state.get('pf_corrected',0):.3f}")
    c4.metric("Capacitor Q", f"{state.get('Q_cap_kvar',0):.0f} kVAr")

    if not hist_df.empty and len(hist_df) > 5:
        fig_ps = make_subplots(rows=2, cols=2,
            subplot_titles=["Demand Profile vs Limit (kW)","Power Factor Evolution",
                            "Reactive Power (kVAr)","Peak Shaving Action"],
            vertical_spacing=0.15)
        if "P_load_kw" in hist_df.columns:
            fig_ps.add_trace(go.Scatter(y=hist_df["P_load_kw"].values, mode="lines",
                line=dict(color="#2196F3",width=2), name="Load"), row=1, col=1)
            fig_ps.add_trace(go.Scatter(y=hist_df.get("demand_15min_kw", hist_df["P_load_kw"]).values, mode="lines",
                line=dict(color="#ff8c00",width=2,dash="dash"), name="15-min avg"), row=1, col=1)
            fig_ps.add_hline(y=350, line_dash="dash", line_color="orange", annotation_text="Target", row=1, col=1)
            fig_ps.add_hline(y=400, line_dash="dash", line_color="red", annotation_text="Limit", row=1, col=1)
        for col_n,row,col,color in [("pf_corrected",1,2,"#00cc66"),("Q_load_kvar",2,1,"#ff8c00"),("Q_cap_kvar",2,1,"#00bcd4")]:
            if col_n in hist_df.columns:
                fig_ps.add_trace(go.Scatter(y=hist_df[col_n].values, mode="lines",
                    line=dict(color=color,width=2), showlegend=False), row=row, col=col)
        if "pf_corrected" in hist_df.columns:
            fig_ps.add_hline(y=0.90, line_dash="dash", line_color="orange", row=1, col=2)
            fig_ps.add_hline(y=0.95, line_dash="dash", line_color="green", row=1, col=2)
        fig_ps.update_layout(template="plotly_dark", height=450, margin=dict(l=0,r=0,t=30,b=0))
        st.plotly_chart(fig_ps, use_container_width=True)

    c1,c2 = st.columns(2)
    with c1:
        st.markdown(f"""**Peak Shaving Status**
- Action: `{state.get('ps_action','normal')}`
- 15-min demand: **{state.get('demand_15min_kw',0):.0f} kW**
- Monthly peak: **{state.get('monthly_peak_kw',0):.0f} kW** (target: 350)
- Peak reduction: **{max(0,420-state.get('monthly_peak_kw',0)):.0f} kW** vs baseline
- Monthly saving: **CHF {max(0,420-state.get('monthly_peak_kw',0))*12.5:.0f}/month**""")
    with c2:
        st.markdown(f"""**Power Factor Correction**
- Raw PF: **{state.get('pf_raw',0):.4f}**
- Corrected PF: **{state.get('pf_corrected',0):.4f}** {'✅' if state.get('pf_ok',True) else '❌'}
- Q load: **{state.get('Q_load_kvar',0):.1f} kVAr**
- Q capacitors: **{state.get('Q_cap_kvar',0):.1f} kVAr**
- Penalty: **CHF {sim.pfc_ctrl._penalty_eur:.2f}** cumulative
- Target: **≥ 0.95** (penalty < 0.90)""")

with tab4:
    st.subheader("🌱 Net Zero & ISO 50001 Monitoring")
    nz = kpis.net_zero_progress_pct
    nz_color = "#00cc66" if nz >= 60 else ("#ff8c00" if nz >= 30 else "#ff3333")
    st.markdown(f"""
    <div style="background:#0d1a2e;padding:16px;border-radius:10px;margin:8px 0;border:1px solid #1a3050">
        <p style="color:#aaa;margin:0;font-size:11px">NET ZERO 2050 PROGRESS</p>
        <h2 style="color:{nz_color};margin:4px 0">{nz:.1f}%</h2>
        <div style="background:#1a2840;border-radius:6px;height:20px;margin:8px 0">
            <div style="background:linear-gradient(90deg,#00cc66,#2196F3);width:{min(100,nz):.0f}%;height:20px;border-radius:6px"></div>
        </div>
        <p style="color:#666;font-size:10px">Target 2030: 30,000 kg CO₂/year | Swiss Energy Strategy 2050</p>
    </div>""", unsafe_allow_html=True)

    c1,c2,c3 = st.columns(3)
    c1.metric("CO₂ Emitted", f"{kpis.co2_total_kg:.2f} kg", help="From grid import (41 gCO₂/kWh Swiss avg)")
    c2.metric("CO₂ Avoided (Solar)", f"{kpis.co2_avoided_kg:.2f} kg")
    c3.metric("EnPI Improvement", f"{kpis.enpi_improvement_pct:.2f}%", delta=f"Target: 5%")

    col_n1, col_n2 = st.columns(2)
    with col_n1:
        # SEU pie
        seu_data = {"Production":55,"Compressed Air":18,"HVAC":15,"Lighting":5,"Other":7}
        fig_seu = go.Figure(go.Pie(labels=list(seu_data.keys()), values=list(seu_data.values()), hole=0.35))
        fig_seu.update_layout(template="plotly_dark", height=260, margin=dict(l=0,r=0,t=20,b=0),
            title="ISO 50001 SEU (Significant Energy Uses)")
        st.plotly_chart(fig_seu, use_container_width=True)
    with col_n2:
        if not hist_df.empty and len(hist_df) > 5:
            fig_co2 = go.Figure()
            if "total_co2_kg" in hist_df.columns:
                fig_co2.add_trace(go.Scatter(y=hist_df["total_co2_kg"].values, mode="lines",
                    line=dict(color="#aaa",width=2), fill="tozeroy", fillcolor="rgba(100,100,100,0.2)", name="CO₂"))
            if "solar_total_kwh" in hist_df.columns:
                avoided = hist_df["solar_total_kwh"] * 0.041
                fig_co2.add_trace(go.Scatter(y=avoided.values, mode="lines",
                    line=dict(color="#00cc66",width=2), fill="tozeroy", fillcolor="rgba(0,204,102,0.15)", name="Avoided"))
            fig_co2.update_layout(template="plotly_dark", height=260,
                margin=dict(l=0,r=0,t=20,b=0), yaxis_title="kg CO₂", title="CO₂ Emitted vs Avoided")
            st.plotly_chart(fig_co2, use_container_width=True)

    # ISO 50001 status table
    st.subheader("ISO 50001:2018 Compliance Status")
    iso_data = [
        {"Clause": "4.1 — Context", "Status": "✅ Documented", "KPI": "—"},
        {"Clause": "6.3 — Energy Baseline", "Status": "✅ Established", "KPI": f"EnB = 8.5 kWh/unit"},
        {"Clause": "6.4 — EnPI", "Status": "✅ Monitored", "KPI": f"Improvement: {kpis.enpi_improvement_pct:.1f}%"},
        {"Clause": "8.1 — Operational Control", "Status": "✅ Active EMS", "KPI": "Peak shaving + PFC + DR"},
        {"Clause": "9.1 — Monitoring", "Status": "✅ Real-time", "KPI": f"Peak: {kpis.peak_demand_kw:.0f} kW | PF: OK"},
        {"Clause": "10.2 — Corrective Actions", "Status": f"⚠️ {len(actions)} actions open", "KPI": "See Actions tab"},
    ]
    st.dataframe(pd.DataFrame(iso_data), use_container_width=True, hide_index=True)

with tab5:
    st.subheader("⚠️ ISO 50001 Corrective Action Plan")
    st.caption("ISO 50001:2018 Clause 10.2 — All actions must be documented and tracked in the EnMS register")
    c1,c2 = st.columns(2)
    c1.metric("Open Actions", len(actions))
    c2.metric("Critical/High", sum(1 for a in actions if a.get("severity") in ("critical","high")))

    for action in actions:
        sev = action.get("severity","medium")
        css = f"action-{sev}"
        urgency = action.get("deadline","")
        is_urgent = any(w in str(urgency) for w in ["Immediate","Board","batch"])
        st.markdown(f"""
        <div class="{css}">
            <b style="font-size:13px">[{sev.upper()}] {action.get('category','')}</b><br>
            <em style="color:#aaa">📊 {action.get('indicator','')}</em><br><br>
            <b>🔧 Action Required:</b><br>
            {action.get('action','')}<br><br>
            <table style="width:100%;font-size:11px">
            <tr>
                <td>👤 <b>Responsible:</b> {action.get('responsible','')}</td>
                <td>⏰ <b>Deadline:</b> <span style="color:{'#ff3333' if is_urgent else '#ff8c00'}">{urgency}</span></td>
            </tr>
            <tr>
                <td>📉 <b>Expected saving:</b> {action.get('expected_saving_pct',0):.0f}%</td>
                <td>📋 <b>Standard:</b> {action.get('standard','ISO 50001')}</td>
            </tr>
            <tr>
                <td colspan="2">🎯 <b>KPI Target:</b> {action.get('kpi','')}</td>
            </tr>
            </table>
        </div>""", unsafe_allow_html=True)

with tab6:
    st.subheader("📅 24h Energy Forecast & LP Optimal Dispatch")
    if forecast and forecast.get("solar"):
        n = forecast.get("n", 96)
        times = [i * 24 / n for i in range(n)]
        fig_fc = make_subplots(rows=3, cols=1,
            subplot_titles=["Solar + Load Forecast (kW)", "Swiss Electricity Price (CHF/kWh)",
                            "Net Load = Load - Solar (kW) — BESS fills the gap"],
            vertical_spacing=0.10, shared_xaxes=True)

        fig_fc.add_trace(go.Scatter(x=times, y=forecast["solar"], name="Solar",
            line=dict(color="#FFD700",width=2), fill="tozeroy", fillcolor="rgba(255,215,0,0.15)"), row=1, col=1)
        fig_fc.add_trace(go.Scatter(x=times, y=forecast["load"], name="Load",
            line=dict(color="#2196F3",width=2)), row=1, col=1)
        fig_fc.add_hline(y=350, line_dash="dash", line_color="orange", row=1, col=1, annotation_text="Peak target")

        fig_fc.add_trace(go.Bar(x=times, y=forecast["prices"],
            marker_color=["#00cc66" if p < 0.25 else ("#ff8c00" if p < 0.32 else "#ff3333")
                         for p in forecast["prices"]], name="Price"), row=2, col=1)

        net_load = [l - s for l, s in zip(forecast["load"], forecast["solar"])]
        fig_fc.add_trace(go.Bar(x=times, y=net_load,
            marker_color=["#ff4444" if v > 0 else "#00cc66" for v in net_load],
            name="Net Load"), row=3, col=1)
        fig_fc.add_hline(y=0, line_color="white", row=3, col=1)

        fig_fc.update_layout(template="plotly_dark", height=560,
            margin=dict(l=0,r=0,t=30,b=0), xaxis3_title="Hour of day", showlegend=True)
        st.plotly_chart(fig_fc, use_container_width=True)

        dt_h = 24 / n
        e_solar = sum(forecast["solar"]) * dt_h
        e_load = sum(forecast["load"]) * dt_h
        e_net = sum(max(0, v) for v in net_load) * dt_h
        c1,c2,c3,c4 = st.columns(4)
        c1.metric("Solar 24h", f"{e_solar:.0f} kWh")
        c2.metric("Load 24h", f"{e_load:.0f} kWh")
        c3.metric("Grid needed", f"{e_net:.0f} kWh")
        c4.metric("Solar Coverage", f"{e_solar/e_load*100:.0f}%")
