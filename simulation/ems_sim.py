"""
EMS Simulation Orchestrator
Integrates all EMS components into a real-time simulation

Author: Wassim BELAID
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Optional
from collections import deque
from datetime import datetime, timedelta

from ems.loads.plant_loads import PlantLoadManager
from ems.generation.solar_bess_tariff import SolarPVModel, BESSModel, SwissTariff
from ems.control.controllers import (
    PeakShavingController, PowerFactorController,
    DemandResponseController, DemandResponseSignal
)
from optimization.ems_optimizer import EMSOptimizer, DispatchResult
from monitoring.iso50001_monitor import EnergyMonitor, ISO50001KPIs


class EMSSimulator:
    """
    Complete EMS simulation for Swiss industrial plant.

    Plant: 405 kW peak load | 150 kWp solar | 300 kWh/75kW BESS
    Features: peak shaving, PFC, demand response, ISO 50001 monitoring
    """

    DT_SIM = 10.0      # 10-second steps
    DT_CONTROL = 60.0  # 1-minute control

    def __init__(self, month: int = 6):
        self.month = month
        self.loads = PlantLoadManager()
        self.solar = SolarPVModel(P_rated_kw=150.0)
        self.bess = BESSModel(E_kwh=300.0, P_max_kw=75.0)
        self.tariff = SwissTariff()
        self.peak_ctrl = PeakShavingController()
        self.pfc_ctrl = PowerFactorController()
        self.dr_ctrl = DemandResponseController()
        self.optimizer = EMSOptimizer(grid_limit_kw=400.0, bat_kwh=300.0, bat_power_kw=75.0)
        self.monitor = EnergyMonitor()

        self._t = 0.0
        self._tick = 0
        self._start_time = datetime.now().replace(hour=0, minute=0, second=0)
        self._sim_time = self._start_time
        self._history: deque = deque(maxlen=3000)
        self._current_state: Optional[Dict] = None

        # Accumulators
        self._grid_import_kwh = 0.0
        self._solar_kwh = 0.0
        self._bess_charge_kwh = 0.0
        self._bess_discharge_kwh = 0.0
        self._total_cost_chf = 0.0
        self._total_co2_kg = 0.0
        self._shed_loads: List[str] = []
        self._forecast = self._generate_forecast()

    def _generate_forecast(self) -> Dict:
        """Generate 24h forecast profiles."""
        n = 96
        solar_profile, load_profile, prices = [], [], []
        for i in range(n):
            h = i * 24 / n
            s_state = self.solar.step(h, dt_s=900, month=self.month)
            solar_profile.append(s_state["power_kw"])
            # Load estimate
            if 6 <= h < 22:
                load_profile.append(280 + 80 * np.sin((h - 6) * np.pi / 16) + np.random.normal(0, 10))
            else:
                load_profile.append(80 + np.random.normal(0, 5))
            prices.append(self.tariff.get_price(h))
        # Reset solar energy counter
        self.solar._energy_kwh = 0.0
        return {"solar": solar_profile, "load": load_profile, "prices": prices, "n": n}

    def step(self, dt: float = None) -> Dict:
        if dt is None:
            dt = self.DT_SIM

        self._t += dt
        self._tick += 1
        self._sim_time += timedelta(seconds=dt)
        hour = (self._sim_time.hour + self._sim_time.minute / 60 +
                self._sim_time.second / 3600)

        # Step loads
        load_state = self.loads.step_all(dt, hour)
        P_load = load_state["P_total_kw"]
        Q_load = load_state["Q_total_kvar"]
        pf = load_state["power_factor"]

        # Step solar
        sol_state = self.solar.step(hour, dt_s=dt, month=self.month)
        P_solar = sol_state["power_kw"]

        # Get price
        price = self.tariff.get_price(hour)
        charge_signal = self.tariff.get_signal(hour)

        # Control (every minute)
        if self._tick % int(self.DT_CONTROL / dt) == 0 or self._tick == 1:
            # 1. LP Optimal dispatch
            dispatch = self.optimizer.solve(
                P_solar, P_load, self.bess.soc, price,
                self.tariff.feedin_rate, dt_h=self.DT_CONTROL / 3600,
                demand_target_kw=350.0
            )
            P_bat_sp = dispatch.P_battery_kw

            # 2. Peak shaving override
            ps = self.peak_ctrl.compute(P_load, self.bess.soc, P_solar, dt)
            if ps["action"] in ("battery_discharge", "emergency_shed"):
                P_bat_sp = ps["battery_setpoint_kw"]

            # 3. Demand response
            dr = self.dr_ctrl.compute(P_load, price, dt)

            # 4. PFC
            pfc = self.pfc_ctrl.compute(P_load, Q_load, dt)
        else:
            dispatch = DispatchResult(P_load - P_solar, 0, P_solar, P_load, 0, 0, 0, True)
            P_bat_sp = 0.0
            ps = {"action": "normal", "demand_15min_kw": P_load,
                  "monthly_peak_kw": self.peak_ctrl._monthly_peak_kw,
                  "monthly_savings_eur": 0, "demand_charge_eur": 0}
            dr = {"dr_signal": "normal", "load_reduction_kw": 0,
                  "action": "none", "event_active": False,
                  "total_reduction_kwh": 0, "dr_revenue_eur": 0, "price_eur_kwh": price}
            pfc = {"pf_corrected": pf, "Q_cap_kvar": 0, "Q_corrected_kvar": Q_load,
                   "n_steps_on": 0, "pf_ok": pf >= 0.90, "penalty_eur": 0, "pf_raw": pf, "pf_target": 0.95, "capacitor_steps": [False]*4, "Q_load_kvar": Q_load}

        # Step BESS
        bess_state = self.bess.step(P_bat_sp, dt)

        # Net grid power
        P_bat_net = -bess_state["power_kw"]  # negative = discharging = supply
        P_grid = P_load - P_solar - P_bat_net
        P_grid = max(-P_solar, P_grid)  # Can't export more than solar

        # Cost and CO2
        bill = self.tariff.compute_bill(
            max(0, P_grid) * dt / 3600,
            P_load, P_solar * dt / 3600, dt / 3600
        )
        self._total_cost_chf += bill["net_cost_chf"]
        self._total_co2_kg += bill["carbon_kg"]

        if P_grid > 0:
            self._grid_import_kwh += P_grid * dt / 3600
        self._solar_kwh += P_solar * dt / 3600

        # ISO 50001 update
        kpis = self.monitor.update(
            max(0, P_grid), P_solar, P_load, pfc["pf_corrected"],
            bill["net_cost_chf"], dt
        )

        state = {
            "timestamp": self._sim_time.isoformat(),
            "t_sim_s": round(self._t, 0),
            "hour": round(hour, 3),

            # Power flows
            "P_load_kw": round(P_load, 2),
            "P_solar_kw": round(P_solar, 2),
            "P_bess_kw": round(bess_state["power_kw"], 2),
            "P_grid_kw": round(P_grid, 2),
            "Q_load_kvar": round(Q_load, 2),

            # Battery
            "soc_pct": bess_state["soc_pct"],
            "bess_status": "charging" if bess_state["power_kw"] > 0.5 else
                           ("discharging" if bess_state["power_kw"] < -0.5 else "idle"),

            # Solar
            "irradiance_wm2": round(sol_state["irradiance_wm2"], 1),

            # Controllers
            "ps_action": ps["action"],
            "demand_15min_kw": ps["demand_15min_kw"],
            "monthly_peak_kw": ps["monthly_peak_kw"],
            "pf_raw": round(pf, 4),
            "pf_corrected": pfc["pf_corrected"],
            "Q_cap_kvar": pfc["Q_cap_kvar"],
            "pf_ok": pfc["pf_ok"],
            "dr_signal": dr["dr_signal"],
            "dr_reduction_kw": dr["load_reduction_kw"],

            # Economics
            "price_chf_kwh": round(price, 4),
            "charge_signal": charge_signal,
            "cost_chf_h": round(bill["net_cost_chf"] * 3600 / dt, 4),
            "total_cost_chf": round(self._total_cost_chf, 2),
            "total_co2_kg": round(self._total_co2_kg, 3),
            "grid_import_kwh": round(self._grid_import_kwh, 2),
            "solar_total_kwh": round(self._solar_kwh, 2),

            # ISO 50001
            "enpi_pct": kpis.enpi_improvement_pct,
            "self_consumption_pct": kpis.self_consumption_pct,
            "netzero_pct": kpis.net_zero_progress_pct,

            # Dispatch
            "dispatch_method": dispatch.method,
        }

        self._current_state = state
        self._history.append(state)
        return state

    def get_history_df(self, n: int = 500) -> pd.DataFrame:
        data = list(self._history)[-n:]
        return pd.DataFrame(data) if data else pd.DataFrame()

    @property
    def kpis(self) -> ISO50001KPIs:
        return self.monitor.kpis

    @property
    def corrective_actions(self) -> List[Dict]:
        return self.monitor.get_corrective_actions()

    @property
    def current_state(self) -> Optional[Dict]:
        return self._current_state

    @property
    def forecast(self) -> Dict:
        return self._forecast
