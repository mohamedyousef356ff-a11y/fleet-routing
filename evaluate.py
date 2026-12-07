import argparse
import json
import time
import pandas as pd

from routing_engine import osrm_matrix, solve_routing

DEFAULT_FLEET = [
    ("Fast Motorcycle", 5),
    ("Small Van", 10),
    ("Large Van", 20),
]


def sequential_baseline_km(matrix: list[list[int]], fleet: list[tuple[str, int]], num_orders: int) -> float:
    """Assign orders 1..N sequentially up to each vehicle's capacity and sum round-trip distance."""
    total_m = 0
    cursor = 1
    for _, cap in fleet:
        if cursor > num_orders:
            break
        batch = list(range(cursor, min(num_orders + 1, cursor + cap)))
        cursor += len(batch)
        nodes = [0] + batch + [0]
        total_m += sum(matrix[a][b] for a, b in zip(nodes, nodes[1:]))
    return round(total_m / 1000.0, 2)


def greedy_nearest_baseline_km(matrix: list[list[int]], fleet: list[tuple[str, int]], num_orders: int) -> float:
    """Greedy nearest-neighbor baseline respecting vehicle capacities."""
    unvisited = set(range(1, num_orders + 1))
    total_m = 0
    # Use largest capacities first to mirror efficient greedy dispatch
    for _, cap in sorted(fleet, key=lambda x: x[1], reverse=True):
        if not unvisited:
            break
        curr = 0
        route = [0]
        for _ in range(cap):
            if not unvisited:
                break
            nxt = min(unvisited, key=lambda node: matrix[curr][node])
            route.append(nxt)
            unvisited.remove(nxt)
            curr = nxt
        route.append(0)
        total_m += sum(matrix[a][b] for a, b in zip(route, route[1:]))
    return round(total_m / 1000.0, 2)


def evaluate_routing(csv_path: str = "amazon_delivery.csv", num_stores: int = 5, orders_per_store: int = 15) -> dict:
    df = pd.read_csv(csv_path)
    valid_df = df[
        (df["Store_Latitude"] != 0)
        & (df["Store_Longitude"] != 0)
        & (df["Drop_Latitude"] != 0)
        & (df["Drop_Longitude"] != 0)
    ].dropna(subset=["Store_Latitude", "Store_Longitude", "Drop_Latitude", "Drop_Longitude"])

    store_counts = (
        valid_df.groupby(["Store_Latitude", "Store_Longitude"])
        .size()
        .sort_values(ascending=False)
    )
    candidate_stores = [
        coords for coords, count in store_counts.items() if count >= orders_per_store
    ][:num_stores]

    runs = []
    feasible_count = 0
    total_seq_km = 0.0
    total_greedy_km = 0.0
    total_opt_km = 0.0
    total_solve_ms = 0.0

    for idx, (s_lat, s_lon) in enumerate(candidate_stores, start=1):
        sub = valid_df[
            (valid_df["Store_Latitude"] == s_lat)
            & (valid_df["Store_Longitude"] == s_lon)
        ].head(orders_per_store)

        depot = (float(s_lat), float(s_lon))
        stops = list(zip(sub["Drop_Latitude"].astype(float), sub["Drop_Longitude"].astype(float)))
        order_ids = sub["Order_ID"].astype(str).tolist()

        t0 = time.perf_counter()
        result = solve_routing(DEFAULT_FLEET, depot, stops, order_ids)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        if not result:
            continue

        matrix = result["distance_matrix"]
        opt_km = round(sum(p["distance_km"] for p in result["plan"]), 2)
        seq_km = sequential_baseline_km(matrix, DEFAULT_FLEET, len(stops))
        greedy_km = greedy_nearest_baseline_km(matrix, DEFAULT_FLEET, len(stops))

        assigned = [o for p in result["plan"] for o in p["orders"]]
        caps_ok = all(len(p["orders"]) <= p["capacity"] for p in result["plan"])
        is_feasible = (len(assigned) == len(stops)) and (len(set(assigned)) == len(stops)) and caps_ok

        if is_feasible:
            feasible_count += 1

        total_seq_km += seq_km
        total_greedy_km += greedy_km
        total_opt_km += opt_km
        total_solve_ms += elapsed_ms

        runs.append({
            "store_index": idx,
            "depot": [round(depot[0], 6), round(depot[1], 6)],
            "orders": len(stops),
            "feasible": is_feasible,
            "sequential_baseline_km": seq_km,
            "greedy_baseline_km": greedy_km,
            "ortools_optimized_km": opt_km,
            "saved_vs_sequential_pct": round(100.0 * (seq_km - opt_km) / seq_km, 2) if seq_km > 0 else 0.0,
            "saved_vs_greedy_pct": round(100.0 * (greedy_km - opt_km) / greedy_km, 2) if greedy_km > 0 else 0.0,
            "total_time_ms": round(elapsed_ms, 2),
        })

    n = len(runs)
    return {
        "solver": "Google OR-Tools CVRP (PATH_CHEAPEST_ARC + GUIDED_LOCAL_SEARCH) + OSRM",
        "dataset": csv_path,
        "stores_evaluated": n,
        "orders_per_store": orders_per_store,
        "fleet": [{"vehicle": name, "capacity": cap} for name, cap in DEFAULT_FLEET],
        "evaluation_note": (
            "CVRP is a combinatorial optimization solver rather than a classifier; "
            "effectiveness is measured by constraint feasibility rate and distance reduction vs. baselines."
        ),
        "summary": {
            "constraint_feasibility_pct": round(100.0 * feasible_count / n, 2) if n else 0.0,
            "total_sequential_baseline_km": round(total_seq_km, 2),
            "total_greedy_baseline_km": round(total_greedy_km, 2),
            "total_ortools_optimized_km": round(total_opt_km, 2),
            "distance_saved_vs_sequential_pct": (
                round(100.0 * (total_seq_km - total_opt_km) / total_seq_km, 2) if total_seq_km > 0 else 0.0
            ),
            "distance_saved_vs_greedy_pct": (
                round(100.0 * (total_greedy_km - total_opt_km) / total_greedy_km, 2) if total_greedy_km > 0 else 0.0
            ),
            "avg_end_to_end_latency_ms": round(total_solve_ms / n, 2) if n else 0.0,
        },
        "per_store_runs": runs,
    }


def main():
    parser = argparse.ArgumentParser(description="Evaluate fleet-routing optimization efficiency.")
    parser.add_argument("--csv", type=str, default="amazon_delivery.csv")
    parser.add_argument("--stores", type=int, default=5)
    parser.add_argument("--orders", type=int, default=15)
    parser.add_argument("--output", type=str, default="metrics.json")
    args = parser.parse_args()

    report = evaluate_routing(csv_path=args.csv, num_stores=args.stores, orders_per_store=args.orders)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
