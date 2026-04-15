"""
EMS LP Optimizer — Optimal dispatch for solar, battery, loads
Minimizes energy cost subject to grid and physical constraints

Author: Wassim BELAID
"""

import numpy as np
from scipy.optimize import linprog
from dataclasses import dataclass
from typing import Dict, List, Optional
import warnings
warnings.filterwarnings("ignore")


@dataclass
class DispatchResult:
    P_grid_kw: float       # Grid import (positive = import, negative = export)
    P_battery_kw: float    # Battery (+charge, -discharge)
    P_solar_kw: float      # Solar used
    P_load_kw: float       # Load served
    P_curtail_kw: float    # Solar curtailed
    P_shed_kw: float       # Load shed
    cost_chf_h: float      # Cost per hour
    feasible: bool
    method: str = "LP"


class EMSOptimizer:
    """
    Linear Programming optimizer for EMS dispatch.

    Objective: minimize cost = grid_import × price - solar_export × feedin
    Subject to:
      P_solar + P_bat_disch + P_grid = P_load - P_shed + P_bat_chg
      SoC bounds, grid limit, battery C-rate
    """

    def __init__(self, grid_limit_kw: float = 400.0,
                 bat_kwh: float = 300.0, bat_power_kw: float = 75.0):
        self.grid_limit_kw = grid_limit_kw
        self.bat_kwh = bat_kwh
        self.bat_power_kw = bat_power_kw

    def solve(self, P_solar_avail_kw: float, P_load_kw: float,
              soc: float, price_chf_kwh: float, feedin_chf_kwh: float = 0.075,
              dt_h: float = 1/60, demand_target_kw: float = 350.0) -> DispatchResult:
        """
        Solve optimal dispatch for current timestep.

        Variables: [P_bat_chg, P_bat_disch, P_grid_import, P_grid_export, P_shed, P_curtail]
        """
        # Battery limits from SoC
        soc_headroom = (0.95 - soc) * self.bat_kwh / dt_h
        soc_avail = (soc - 0.10) * self.bat_kwh / dt_h
        P_chg_max = min(self.bat_power_kw, soc_headroom)
        P_disch_max = min(self.bat_power_kw, soc_avail)

        # Cost: minimize grid import cost, maximize export revenue, penalize shedding
        # x = [P_chg, P_disch, P_import, P_export, P_shed, P_curtail]
        c_chg   = price_chf_kwh * dt_h * 0.96       # Charging costs grid price × eta
        c_disch = 0.001                               # Small cost for battery use
        c_import = price_chf_kwh * dt_h
        c_export = -feedin_chf_kwh * dt_h            # Revenue from export
        c_shed   = 10.0 * dt_h                        # Heavy penalty for shedding
        c_curt   = 0.001                              # Small penalty for curtailment

        c = [c_chg, c_disch, c_import, c_export, c_shed, c_curt]

        # Power balance: P_solar - P_curtail + P_import - P_export + P_disch - P_chg = P_load - P_shed
        # Rearranged: -P_chg + P_disch + P_import - P_export - P_shed + 0×P_curt = P_load - P_solar
        A_eq = [[-1, 1, 1, -1, -1, -1]]
        b_eq = [P_load_kw - P_solar_avail_kw]

        # Peak demand limit on grid import
        A_ub = [[0, 0, 1, 0, 0, 0]]
        b_ub = [min(self.grid_limit_kw, demand_target_kw)]

        bounds = [
            (0, max(0, P_chg_max)),        # P_chg
            (0, max(0, P_disch_max)),      # P_disch
            (0, self.grid_limit_kw),       # P_import
            (0, P_solar_avail_kw),         # P_export
            (0, P_load_kw),                # P_shed
            (0, P_solar_avail_kw),         # P_curtail
        ]

        try:
            result = linprog(c, A_ub=A_ub, b_ub=b_ub,
                           A_eq=A_eq, b_eq=b_eq,
                           bounds=bounds, method="highs")
            if result.success:
                x = result.x
                P_bat_net = x[1] - x[0]  # Net battery (+ = discharge)
                cost = result.fun
                return DispatchResult(
                    P_grid_kw=round(x[2] - x[3], 3),
                    P_battery_kw=round(-P_bat_net, 3),  # + = charge for consistency
                    P_solar_kw=round(P_solar_avail_kw - x[5], 3),
                    P_load_kw=round(P_load_kw - x[4], 3),
                    P_curtail_kw=round(x[5], 3),
                    P_shed_kw=round(x[4], 3),
                    cost_chf_h=round(max(0, cost), 5),
                    feasible=True, method="LP-HiGHS",
                )
        except Exception:
            pass

        # Fallback rule-based
        P_solar_use = min(P_solar_avail_kw, P_load_kw)
        P_deficit = P_load_kw - P_solar_use
        P_bat = min(P_deficit, P_disch_max)
        P_grid = max(0, P_deficit - P_bat)
        return DispatchResult(
            P_grid_kw=round(P_grid, 3),
            P_battery_kw=round(-P_bat, 3),
            P_solar_kw=round(P_solar_use, 3),
            P_load_kw=round(P_load_kw, 3),
            P_curtail_kw=0, P_shed_kw=0,
            cost_chf_h=round(P_grid * price_chf_kwh * dt_h, 5),
            feasible=True, method="Rule-based",
        )

    def solve_24h(self, solar_profile: List[float], load_profile: List[float],
                  prices: List[float], soc_init: float = 0.6) -> List[DispatchResult]:
        """Solve 24h ahead dispatch plan."""
        results = []
        soc = soc_init
        n = len(solar_profile)
        dt_h = 24 / n

        for i in range(n):
            r = self.solve(solar_profile[i], load_profile[i],
                          soc, prices[i], dt_h=dt_h)
            # Update SoC
            dE = -r.P_battery_kw * dt_h
            soc += dE / self.bat_kwh
            soc = np.clip(soc, 0.10, 0.95)
            results.append(r)
        return results
