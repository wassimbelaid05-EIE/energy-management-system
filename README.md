# ⚡ Energy Management System (EMS)

[![Python](https://img.shields.io/badge/Python-3.10+-blue)](https://python.org)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.32+-red)](https://streamlit.io)
[![SciPy](https://img.shields.io/badge/SciPy-1.12+-orange)](https://scipy.org)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

> **Enterprise-grade Energy Management System** for Swiss industrial facilities. Implements ISO 50001 energy management, peak shaving, power factor correction, demand response, solar+battery optimization, and Net Zero tracking — with detailed Excel/PDF reporting and corrective action plans.

---

## 🇨🇭 Swiss Industrial Context

Switzerland's energy targets:
- **Net Zero 2050** (Federal Energy Strategy 2050)
- **CO₂ Act** — mandatory reporting for large consumers
- **ISO 50001** — Energy Management System certification
- **Swissgrid** — Grid tariff with peak demand charges
- **Pronovo** — Renewable energy certificates

This EMS helps industrial plants:
- Reduce energy bills by **15–30%** via peak shaving
- Achieve **ISO 50001** certification
- Meet **Net Zero** commitments
- Optimize **solar + battery** self-consumption

---

## 🎯 Features

### Energy Monitoring
- Real-time power consumption (all production lines, HVAC, lighting, utilities)
- Power quality: power factor, THD, voltage unbalance
- Energy KPIs: OEE, SEC (Specific Energy Consumption), EnPI
- ISO 50001 baseline and significant energy use (SEU) tracking

### Peak Shaving
- Demand charge optimization (€/kW peak)
- Battery dispatch for peak reduction
- Load curtailment scheduling
- 15-minute demand measurement window management

### Power Factor Correction (IEC 61000-3-12)
- Reactive power monitoring (Q, cos φ)
- Capacitor bank control (automatic switching)
- Penalty avoidance (cos φ < 0.9 tariff surcharge)
- Harmonic analysis

### Demand Response
- Grid operator signals integration
- Load flexibility scheduling
- Interruptible loads identification
- Emergency load shedding cascade

### Renewable Integration
- Solar PV production optimization
- Battery storage dispatch (BESS)
- Self-consumption maximization
- Feed-in tariff optimization
- Green hydrogen readiness

### Reporting (Excel + PDF)
- ISO 50001 energy review report
- Monthly energy bill analysis
- CO₂ / Net Zero progress tracking
- Corrective action plans with responsibilities
- EnMS audit trail

---

## 📁 Structure

```
energy-management-system/
├── ems/
│   ├── loads/           # Load models (production, HVAC, utilities)
│   ├── generation/      # Solar PV model
│   ├── storage/         # Battery BESS model
│   ├── grid/            # Grid connection, tariff
│   ├── tariff/          # Swiss electricity tariff
│   └── control/         # Peak shaving, PFC, DR controllers
├── optimization/        # LP/MILP dispatch optimizer
├── monitoring/          # KPI, ISO 50001, EnPI
├── reporting/           # Excel + PDF generator
├── simulation/          # Industrial plant simulator
├── dashboard/           # Streamlit EMS dashboard
└── tests/
```

---

## ⚡ Quick Start

```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```

---

## 🏭 Plant Configuration

| Zone | Load | Peak Power | Priority |
|------|------|-----------|----------|
| Production Line 1 | CNC machines | 120 kW | Critical |
| Production Line 2 | Assembly robots | 85 kW | High |
| Compressors | Air supply | 75 kW | High |
| HVAC | Climate control | 60 kW | Medium |
| Lighting | All areas | 25 kW | Low |
| Utilities | Pumps, conveyors | 40 kW | Medium |

**Total installed:** 405 kW | **Solar PV:** 150 kWp | **BESS:** 300 kWh / 75 kW

---

## 👤 Author

**Wassim BELAID** — MSc Electrical Engineering, HES-SO Lausanne
[GitHub](https://github.com/wassimbelaid05-EIE)
