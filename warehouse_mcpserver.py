#in terminal  uv add "mcp[cli]" pydantic numpy

### IMPORTING PACKAGES AND SETTING UP INSTANCE 
import sys
import json
from enum import Enum
from mcp.server.fastmcp import FastMCP
from pydantic import Field
from warehouse_sim import (
    run_simulation,
    side_aisles,
    product_positions as base_product_positions,
    START_POINTS,
)
from slotting_engine import get_product_positions as slotting_get_product_positions

# Initialize FastMCP server
mcp = FastMCP("warehouse_simulator")


class SlottingStrategy(str, Enum):
    current = "current"
    random = "random"
    woi = "woi"
    cslap = "cslap"
    golden_zone = "golden_zone"
    cbs = "cbs"

# BAD print("Processing request")
# GOOD print("Processing request", file=sys.stderr) 

@mcp.tool()
def run_sim(
    num_operators: int = Field(..., description="The exact number of picking operators to simulate."),
    slotting_strategy: str = Field(default="current", description="Slotting strategy: one of current, random, woi, cslap, golden_zone, cbs.",), ) -> str:
    """
    Runs a discrete-event simulation of warehouse order picking operations.
    
    WHAT THIS SIMULATION MODELS:
    - Picker routing: Operators navigate through warehouse aisles using optimized paths (Floyd-Warshall algorithm)
    - Travel time: Time to move between product locations based on distance and speed (3.3 inches/second)
    - Picking time: Time to pick items from racks, which varies by floor level (1-7 floors)
    - Operator resource constraints: Each operator can process one order at a time (SimPy resource model)
    - Waiting time: Time orders wait in queue when all operators are busy
    - Route optimization: Genetic algorithm optimizes the order in which products are visited within each order
    
    WHAT THIS SIMULATION DOES NOT MODEL:
    - Staging areas, outbound dock capacity, or dock doors
    - Zone assignments or zone-based picking strategies
    - Load balancing to docks or downstream processes
    - Any processes after picking is complete (packing, shipping, etc.)
    - Inventory management or stock replenishment
    
    IMPORTANT UNITS:
    - All distances are in INCHES (not meters, not feet)
    - Times are in seconds (converted to hours/minutes in output)
    - Speed is 3.3 inches/second
    
    Args:
        num_operators: Number of picking operators (employees) to simulate. Each operator can handle one order at a time.
        slotting_strategy: One of: current, random, woi, cslap, golden_zone, cbs.
    
    Returns:
        JSON string with simulation results including parameters, metrics (total distance, times, KPIs).
    """
    try:
        strategy_val = slotting_strategy.strip().lower() if slotting_strategy else "current"
        if strategy_val not in ("current", "random", "woi", "cslap", "golden_zone", "cbs"):
            strategy_val = "current"
        product_positions = slotting_get_product_positions(
            strategy=strategy_val,
            base_coords_path="produits_coords_final.csv",
            all_orders_path="all_orders.csv",
            all_specifics_path="all_specifics.csv",
        )
        if not product_positions:
            product_positions = base_product_positions

        all_paths, picklists, picklist_numbers, results, makespan_sec = run_simulation(
            SPEED=3.3,
            PICK_TIME_PER_FLOOR={1: 5.0, 2: 4.0, 3: 3.0, 4: 5.0, 5: 7.0, 6: 8.0, 7: 9.0},
            side_aisles=side_aisles,
            product_positions=product_positions,
            START_POINTS=START_POINTS,
            nb_operateur=num_operators,
            Annee_picklist=2018,
            Mois_picklist=1,
            Jour_picklist=29,
        )
        total_time_sec = sum([res[3] for res in results])
        total_dist = sum([res[2] for res in results])
        total_wait_time_sec = sum([res[4] for res in results]) if results and len(results[0]) > 4 else 0.0
        n_orders = len(picklists)
        sim_hours = makespan_sec / 3600.0 if makespan_sec else 0.0

        if n_orders == 0:
            metrics = {
                "total_distance_inches": 0.0,
                "total_distance_meters": 0.0,
                "total_hours": 0.0,
                "total_waiting_time_min": 0.0,
                "average_time_per_order_min": 0.0,
                "average_travel_distance_inches": 0.0,
                "average_pick_cycle_time_mins": 0.0,
                "total_wait_time_mins": 0.0,
                "throughput_orders_per_hour": 0.0,
            }
        else:
            metrics = {
                "total_distance_inches": round(total_dist, 2),
                "total_distance_meters": round(total_dist * 0.0254, 2),
                "total_hours": round(sim_hours, 2),
                "total_waiting_time_min": round(total_wait_time_sec / 60, 2),
                "average_time_per_order_min": round((total_time_sec / n_orders) / 60, 2),
                "average_travel_distance_inches": round(total_dist / n_orders, 2),
                "average_pick_cycle_time_mins": round((total_time_sec / n_orders) / 60, 2),
                "total_wait_time_mins": round(total_wait_time_sec / 60, 2),
                "throughput_orders_per_hour": round(n_orders / sim_hours, 2) if sim_hours else 0.0,
            }

        data = {
            "units": {
                "distance": "inches",
                "time": "seconds (converted to hours/minutes in metrics)",
                "speed": "3.3 inches/second",
            },
            "parameters": {
                "number_of_operators": num_operators,
                "slotting_strategy": strategy_val,
                "order_completed": n_orders,
            },
            "metrics": metrics,
        }
        return json.dumps(data, indent=4)

    except Exception as e:
        print(f"run_sim error: {e}", file=sys.stderr)
        error_data = {"error": str(e), "status": "failed"}
        return json.dumps(error_data, indent=4)

### RUN SERVER 
def main():
    mcp.run(transport="stdio")

# /Users/myriamdardour/Desktop/BT_CODE
if __name__ == "__main__":
    main()