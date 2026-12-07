import io
import json
import os
import pandas as pd
import requests
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from routing_engine import load_saved_plan, solve_routing

DEFAULT_FLEET = [
    ("Fast Motorcycle", 5),
    ("Small Van", 10),
    ("Large Van", 20),
]

app = FastAPI(
    title="Fleet Delivery Routing API",
    description="Capacitated Vehicle Routing Problem (CVRP) API using OSRM and Google OR-Tools.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class VehicleSpec(BaseModel):
    vehicle: str = Field(..., min_length=1)
    capacity: int = Field(..., gt=0)


class OrderSpec(BaseModel):
    order_id: str | None = None
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)


class OptimizeRequest(BaseModel):
    fleet: list[VehicleSpec] = Field(
        default_factory=lambda: [
            VehicleSpec(vehicle=name, capacity=cap) for name, cap in DEFAULT_FLEET
        ]
    )
    depot: tuple[float, float] = Field(..., description="(latitude, longitude) of the depot")
    orders: list[OrderSpec] = Field(..., min_length=1)
    include_matrix: bool = False


def serialize_plan(data: dict, include_matrix: bool = False) -> dict:
    """Format a routing result dictionary as a JSON-friendly API response."""
    locations = [[float(loc[0]), float(loc[1])] for loc in data["locations"]]
    plan_items = []
    for p in data["plan"]:
        orders = [int(n) for n in p["orders"]]
        route_coords = (
            [locations[n] for n in ([0] + orders + [0])] if orders else []
        )
        plan_items.append({
            "vehicle": str(p["vehicle"]),
            "capacity": int(p["capacity"]),
            "orders": orders,
            "order_labels": [str(lbl) for lbl in p.get("order_labels", [f"Order {n}" for n in orders])],
            "orders_count": len(orders),
            "distance_km": float(p["distance_km"]),
            "route_coordinates": route_coords,
        })

    total_km = round(sum(p["distance_km"] for p in plan_items), 2)
    active_vehicles = sum(1 for p in plan_items if p["orders_count"] > 0)

    response = {
        "total_orders": max(0, len(locations) - 1),
        "active_vehicles": active_vehicles,
        "total_vehicles": len(data["fleet"]),
        "total_distance_km": total_km,
        "depot": locations[0] if locations else None,
        "plan": plan_items,
    }
    if include_matrix:
        response["distance_matrix_meters"] = [
            [int(v) for v in row] for row in data["distance_matrix"]
        ]
    return response


def run_solver(
    fleet_tuples: list[tuple[str, int]],
    depot: tuple[float, float],
    stops: list[tuple[float, float]],
    order_ids: list[str],
    include_matrix: bool = False,
) -> dict:
    if not fleet_tuples:
        raise HTTPException(status_code=400, detail="Fleet must contain at least one vehicle with capacity > 0.")
    if not stops:
        raise HTTPException(status_code=400, detail="Orders list cannot be empty.")

    total_cap = sum(cap for _, cap in fleet_tuples)
    if len(stops) > total_cap:
        raise HTTPException(
            status_code=400,
            detail=f"Total orders ({len(stops)}) exceed total fleet capacity ({total_cap}).",
        )

    try:
        result = solve_routing(fleet_tuples, depot, stops, order_ids)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"OSRM distance service error: {exc}") from exc

    if not result:
        raise HTTPException(status_code=422, detail="No valid routing solution found.")

    return serialize_plan(result, include_matrix=include_matrix)


@app.get("/")
def root():
    return {
        "service": "Fleet Delivery Routing API",
        "docs": "/docs",
        "health": "/health",
        "endpoints": ["GET /default-plan", "GET /metrics", "POST /optimize", "POST /optimize-csv"],
    }


@app.get("/health")
def health():
    return {
        "status": "ok",
        "has_default_plan": os.path.exists("fleet_plan.pkl"),
    }


@app.get("/default-plan")
def default_plan(include_matrix: bool = Query(False)):
    loaded = load_saved_plan()
    if not loaded:
        raise HTTPException(status_code=404, detail="Precomputed fleet_plan.pkl not found.")
    return serialize_plan(loaded, include_matrix=include_matrix)


@app.get("/metrics")
def metrics():
    if not os.path.exists("metrics.json"):
        raise HTTPException(status_code=404, detail="Benchmark metrics.json not found. Run evaluate.py first.")
    with open("metrics.json", "r", encoding="utf-8") as f:
        return json.load(f)


@app.post("/optimize")
def optimize(payload: OptimizeRequest):
    fleet_tuples = [(v.vehicle, v.capacity) for v in payload.fleet]
    stops = [(o.lat, o.lon) for o in payload.orders]
    order_ids = [
        o.order_id if o.order_id else f"Order {i + 1}"
        for i, o in enumerate(payload.orders)
    ]
    return run_solver(
        fleet_tuples,
        payload.depot,
        stops,
        order_ids,
        include_matrix=payload.include_matrix,
    )


@app.post("/optimize-csv")
async def optimize_csv(
    file: UploadFile = File(..., description="Orders CSV file (e.g. amazon_delivery.csv)"),
    max_orders: int = Query(15, ge=1, le=100),
    drop_lat_col: str = Query("Drop_Latitude"),
    drop_lon_col: str = Query("Drop_Longitude"),
    id_col: str | None = Query("Order_ID"),
    depot_lat: float | None = Query(None, ge=-90, le=90),
    depot_lon: float | None = Query(None, ge=-180, le=180),
    fleet_json: str | None = Query(
        None,
        description='Optional JSON array, e.g. [{"vehicle":"Van","capacity":15}]',
    ),
    include_matrix: bool = Query(False),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded CSV file is empty.")

    try:
        df = pd.read_csv(io.BytesIO(raw))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse CSV: {exc}") from exc

    for col in (drop_lat_col, drop_lon_col):
        if col not in df.columns:
            raise HTTPException(status_code=400, detail=f"Column '{col}' not found in CSV.")

    sub_df = df.head(max_orders).reset_index(drop=True)
    if sub_df.empty:
        raise HTTPException(status_code=400, detail="CSV contains no rows.")

    if depot_lat is not None and depot_lon is not None:
        depot = (depot_lat, depot_lon)
    elif "Store_Latitude" in sub_df.columns and "Store_Longitude" in sub_df.columns:
        depot = (float(sub_df["Store_Latitude"].iloc[0]), float(sub_df["Store_Longitude"].iloc[0]))
    else:
        raise HTTPException(
            status_code=400,
            detail="Provide depot_lat & depot_lon or include Store_Latitude & Store_Longitude columns.",
        )

    fleet_tuples = DEFAULT_FLEET
    if fleet_json:
        try:
            parsed_fleet = json.loads(fleet_json)
            fleet_tuples = [(str(item["vehicle"]), int(item["capacity"])) for item in parsed_fleet if int(item["capacity"]) > 0]
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid fleet_json format: {exc}") from exc

    stops = list(zip(sub_df[drop_lat_col].astype(float), sub_df[drop_lon_col].astype(float)))
    if id_col and id_col in sub_df.columns:
        order_ids = sub_df[id_col].astype(str).tolist()
    else:
        order_ids = [f"Order {i + 1}" for i in range(len(stops))]

    return run_solver(fleet_tuples, depot, stops, order_ids, include_matrix=include_matrix)


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("api:app", host="0.0.0.0", port=port)
