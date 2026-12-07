import os
import pickle
import requests
from ortools.constraint_solver import routing_enums_pb2, pywrapcp


def osrm_matrix(locations: list[tuple[float, float]]) -> list[list[int]]:
    """Fetch pairwise driving distances (in meters) from OSRM."""
    coords = ";".join(f"{lon},{lat}" for lat, lon in locations)
    url = f"http://router.project-osrm.org/table/v1/driving/{coords}?annotations=distance"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    return [[int(d or 0) for d in row] for row in resp.json()["distances"]]


def solve_routing(
    fleet: list[tuple[str, int]],
    depot: tuple[float, float],
    stops: list[tuple[float, float]],
    order_ids: list[str] | None = None,
) -> dict | None:
    """Solve the capacitated vehicle routing problem using OSRM distances and OR-Tools."""
    locations = [depot] + stops
    matrix = osrm_matrix(locations)

    capacities = [cap for _, cap in fleet]
    demands = [0] + [1] * len(stops)

    manager = pywrapcp.RoutingIndexManager(len(locations), len(fleet), 0)
    routing = pywrapcp.RoutingModel(manager)

    dist_cb = routing.RegisterTransitCallback(
        lambda i, j: matrix[manager.IndexToNode(i)][manager.IndexToNode(j)]
    )
    routing.SetArcCostEvaluatorOfAllVehicles(dist_cb)

    demand_cb = routing.RegisterUnaryTransitCallback(lambda i: demands[manager.IndexToNode(i)])
    routing.AddDimensionWithVehicleCapacity(demand_cb, 0, capacities, True, "Capacity")

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.seconds = 2

    solution = routing.SolveWithParameters(params)
    if not solution:
        return None

    plan = []
    for v, (name, cap) in enumerate(fleet):
        index = routing.Start(v)
        nodes = []
        while not routing.IsEnd(index):
            nodes.append(manager.IndexToNode(index))
            index = solution.Value(routing.NextVar(index))
        nodes.append(0)

        orders = nodes[1:-1]
        km = sum(matrix[a][b] for a, b in zip(nodes, nodes[1:])) / 1000
        labels = [order_ids[n - 1] if order_ids else f"Order {n}" for n in orders]
        plan.append({
            "vehicle": name,
            "capacity": cap,
            "orders": orders,
            "order_labels": labels,
            "distance_km": round(km, 2),
        })

    return {
        "fleet": fleet,
        "locations": locations,
        "distance_matrix": matrix,
        "plan": plan,
    }


def load_saved_plan(pkl_path: str = "fleet_plan.pkl") -> dict | None:
    """Load a precomputed routing plan pickle if it exists."""
    if not os.path.exists(pkl_path):
        return None
    with open(pkl_path, "rb") as f:
        loaded = pickle.load(f)
    for p in loaded["plan"]:
        if "order_labels" not in p:
            p["order_labels"] = [f"Order {n}" for n in p["orders"]]
    return loaded
