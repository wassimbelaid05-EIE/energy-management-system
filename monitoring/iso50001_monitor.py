"""
ISO 50001 Energy Monitoring & Net Zero Tracker
EnPI, SEU, Energy Review, Carbon accounting

Author: Wassim BELAID
"""

import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from datetime import datetime
from collections import deque


@dataclass
class ISO50001KPIs:
    """ISO 50001 Key Performance Indicators."""
    # Energy Performance Indicators (EnPI)
    sec_kwh_unit: float = 0.0        # Specific Energy Consumption (kWh/unit produced)
    sec_baseline: float = 8.5        # Baseline SEC from energy review
    enpi_improvement_pct: float = 0.0

    # Significant Energy Uses (SEU)
    seu_production_pct: float = 0.0   # % of total energy for production
    seu_hvac_pct: float = 0.0
    seu_compressed_air_pct: float = 0.0
    seu_lighting_pct: float = 0.0

    # Consumption
    total_kwh: float = 0.0
    grid_kwh: float = 0.0
    solar_kwh: float = 0.0
    self_consumption_pct: float = 0.0

    # Cost
    total_cost_chf: float = 0.0
    cost_per_kwh: float = 0.0

    # Carbon (Net Zero)
    co2_total_kg: float = 0.0
    co2_grid_kg: float = 0.0
    co2_avoided_kg: float = 0.0      # From solar
    net_zero_progress_pct: float = 0.0
    co2_target_kg_year: float = 50000  # Annual target

    # Peak
    peak_demand_kw: float = 0.0
    demand_charge_chf: float = 0.0
    peak_reduction_pct: float = 0.0


class EnergyMonitor:
    """
    ISO 50001 compliant energy monitoring.
    Tracks EnPI, SEU, baseline deviation, Net Zero progress.
    """

    BASELINE_DEMAND_KW = 420.0   # kW without EMS (historical)
    BASELINE_PF = 0.82           # PF without PFC
    CO2_TARGET_2030 = 30000      # kg/year (Swiss Net Zero pathway)

    def __init__(self):
        self._kpis = ISO50001KPIs()
        self._history: deque = deque(maxlen=8760)  # 1 year at 1h
        self._monthly_data: List[Dict] = []
        self._t_hours = 0.0
        self._units_produced = 0

        # Accumulators
        self._total_kwh = 0.0
        self._grid_kwh = 0.0
        self._solar_kwh = 0.0
        self._co2_kg = 0.0
        self._cost_chf = 0.0
        self._peak_kw = 0.0
        self._pf_sum = 0.0
        self._pf_count = 0

    def update(self, P_grid_kw: float, P_solar_kw: float, P_load_kw: float,
               power_factor: float, cost_chf: float, dt_s: float,
               units_per_hour: float = 120.0) -> ISO50001KPIs:
        dt_h = dt_s / 3600
        self._t_hours += dt_h

        # Energy accumulation
        E_grid = max(0, P_grid_kw) * dt_h
        E_solar = P_solar_kw * dt_h
        E_load = P_load_kw * dt_h

        self._total_kwh += E_load
        self._grid_kwh += E_grid
        self._solar_kwh += E_solar
        self._co2_kg += E_grid * 41 / 1000   # Swiss grid: 41 gCO2/kWh
        self._cost_chf += cost_chf
        self._peak_kw = max(self._peak_kw, P_load_kw)
        self._pf_sum += power_factor
        self._pf_count += 1
        self._units_produced += units_per_hour * dt_h

        # EnPI: SEC (kWh per unit)
        sec = self._total_kwh / max(self._units_produced, 1)
        enpi_improvement = (self._kpis.sec_baseline - sec) / self._kpis.sec_baseline * 100

        # Self-consumption
        sc_pct = self._solar_kwh / max(self._total_kwh, 0.001) * 100

        # CO2 avoided (solar vs grid)
        co2_avoided = self._solar_kwh * 41 / 1000

        # Net Zero progress (vs 2019 baseline of 80,000 kg/year)
        baseline_co2 = 80000
        annual_rate = self._co2_kg / max(self._t_hours, 1) * 8760
        nz_progress = max(0, (baseline_co2 - annual_rate) / (baseline_co2 - self.CO2_TARGET_2030) * 100)

        self._kpis = ISO50001KPIs(
            sec_kwh_unit=round(sec, 3),
            sec_baseline=8.5,
            enpi_improvement_pct=round(enpi_improvement, 2),
            seu_production_pct=round(55.0, 1),
            seu_hvac_pct=round(15.0, 1),
            seu_compressed_air_pct=round(18.0, 1),
            seu_lighting_pct=round(5.0, 1),
            total_kwh=round(self._total_kwh, 3),
            grid_kwh=round(self._grid_kwh, 3),
            solar_kwh=round(self._solar_kwh, 3),
            self_consumption_pct=round(sc_pct, 2),
            total_cost_chf=round(self._cost_chf, 2),
            cost_per_kwh=round(self._cost_chf / max(self._total_kwh, 0.001), 4),
            co2_total_kg=round(self._co2_kg, 3),
            co2_grid_kg=round(self._co2_kg, 3),
            co2_avoided_kg=round(co2_avoided, 3),
            net_zero_progress_pct=round(min(100, nz_progress), 1),
            co2_target_kg_year=self.CO2_TARGET_2030,
            peak_demand_kw=round(self._peak_kw, 2),
            demand_charge_chf=round(self._peak_kw * 12.5, 0),
            peak_reduction_pct=round(
                (self.BASELINE_DEMAND_KW - self._peak_kw) / self.BASELINE_DEMAND_KW * 100, 1),
        )

        snap = {
            "t_h": round(self._t_hours, 3),
            "P_grid": round(P_grid_kw, 2),
            "P_solar": round(P_solar_kw, 2),
            "P_load": round(P_load_kw, 2),
            "pf": round(power_factor, 4),
            "co2_kg_h": round(E_grid * 41 / 1000, 4),
            "cost_chf_h": round(cost_chf, 4),
            "soc_pct": 0,
        }
        self._history.append(snap)
        return self._kpis

    @property
    def kpis(self) -> ISO50001KPIs:
        return self._kpis

    def get_history_list(self, n: int = 500) -> List[Dict]:
        return list(self._history)[-n:]

    def get_corrective_actions(self) -> List[Dict]:
        """Generate ISO 50001 corrective action plan based on KPIs."""
        actions = []
        k = self._kpis

        if k.enpi_improvement_pct < 5:
            actions.append({
                "category": "Energy Performance",
                "indicator": f"EnPI improvement: {k.enpi_improvement_pct:.1f}% < target 5%",
                "severity": "high",
                "action": "Conduct detailed energy audit on production lines PL1 and PL2. Identify top 3 energy waste sources. Implement variable speed drives on motors > 7.5kW.",
                "responsible": "Energy Manager + Production Engineering",
                "deadline": "Within 60 days",
                "expected_saving_pct": 8,
                "standard": "ISO 50001:2018 Clause 9.1",
                "kpi": "SEC reduction ≥ 5% vs baseline",
            })

        if k.self_consumption_pct < 60:
            actions.append({
                "category": "Solar Self-Consumption",
                "indicator": f"Self-consumption: {k.self_consumption_pct:.1f}% < target 60%",
                "severity": "medium",
                "action": "Optimize battery charging schedule to maximize solar self-consumption. Shift deferrable loads (EV charging, process heating) to solar peak hours (10:00-15:00). Review battery dispatch algorithm.",
                "responsible": "EMS Operator + IT Department",
                "deadline": "Within 30 days",
                "expected_saving_pct": 5,
                "standard": "ISO 50001:2018 Clause 6.3",
                "kpi": "Self-consumption ≥ 60%",
            })

        if k.peak_demand_kw > 370:
            actions.append({
                "category": "Peak Demand Management",
                "indicator": f"Peak demand: {k.peak_demand_kw:.0f} kW > target 350 kW",
                "severity": "high",
                "action": "Activate peak shaving battery protocol. Implement load staggering for production line starts. Program HVAC pre-cooling before peak hours. Review demand response contract with Swissgrid.",
                "responsible": "Energy Manager + Facility Management",
                "deadline": "Immediate — next billing cycle",
                "expected_saving_pct": 12,
                "standard": "Swissgrid Grid Code / Swiss Electricity Act",
                "kpi": "Peak demand ≤ 350 kW",
            })

        if k.co2_total_kg / max(self._t_hours / 8760, 0.001) > self.CO2_TARGET_2030 * 1.2:
            actions.append({
                "category": "Net Zero / Carbon",
                "indicator": f"CO₂ on track to exceed target by >20%",
                "severity": "critical",
                "action": "Accelerate renewable energy procurement (PPA). Evaluate additional PV capacity (100 kWp roof expansion). Investigate green hydrogen for process heat. Offset residual emissions via Swiss Gold Standard credits.",
                "responsible": "CEO + Sustainability Manager",
                "deadline": "Within 90 days — Board reporting required",
                "expected_saving_pct": 25,
                "standard": "Swiss CO₂ Act / ISO 14064",
                "kpi": f"CO₂ < {self.CO2_TARGET_2030:,} kg/year by 2030",
            })

        if k.seu_compressed_air_pct > 20:
            actions.append({
                "category": "Compressed Air (SEU)",
                "indicator": f"Compressed air: {k.seu_compressed_air_pct:.0f}% of energy (>20% = significant)",
                "severity": "medium",
                "action": "Conduct compressed air leak audit (target: <5% leakage). Install pressure differential monitoring. Optimize compressor staging. Replace aging compressor CP2 with IE4-efficiency unit.",
                "responsible": "Maintenance Department + Energy Manager",
                "deadline": "Within 45 days",
                "expected_saving_pct": 15,
                "standard": "ISO 11011 (Compressed air energy audit)",
                "kpi": "Compressed air losses < 15% of total energy",
            })

        if k.cost_per_kwh > 0.22:
            actions.append({
                "category": "Energy Procurement",
                "indicator": f"Avg cost: CHF {k.cost_per_kwh:.3f}/kWh > target CHF 0.22/kWh",
                "severity": "medium",
                "action": "Renegotiate electricity supply contract (HTA tariff). Evaluate direct market access (≥1 GWh/year threshold). Optimize load timing to maximize off-peak hours. Review demand charge structure with Romande Energie.",
                "responsible": "CFO + Energy Manager + Procurement",
                "deadline": "Before next contract renewal",
                "expected_saving_pct": 8,
                "standard": "Swiss Electricity Act (LApEl)",
                "kpi": "Energy cost ≤ CHF 0.22/kWh",
            })

        if not actions:
            actions.append({
                "category": "Continuous Improvement",
                "indicator": "All KPIs within targets",
                "severity": "low",
                "action": "All energy KPIs are meeting targets. Continue monitoring and maintain ISO 50001 documentation. Schedule next annual energy review. Consider stretch targets for next cycle.",
                "responsible": "Energy Manager",
                "deadline": "Annual review — next cycle",
                "expected_saving_pct": 3,
                "standard": "ISO 50001:2018 Clause 10.2",
                "kpi": "Continuous improvement per ISO 50001",
            })

        return actions
