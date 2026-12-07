---
title: Fleet Delivery Routing API
emoji: 🚚
colorFrom: green
colorTo: teal
sdk: gradio
sdk_version: 6.33.0
app_file: hf_app.py
pinned: false
---

# Fleet Delivery Routing (`fleet-routing`)

A Capacitated Vehicle Routing Problem (CVRP) solver, REST API, and interactive map dashboard built with **Google OR-Tools**, **OSRM**, **FastAPI**, **Folium**, and **Streamlit**.

## Features

- **REST API (`api.py`):** FastAPI backend with CORS enabled and interactive Swagger docs (`/docs`):
  - `GET /health`: Service health & default plan status.
  - `GET /default-plan`: Returns the precomputed `fleet_plan.pkl` routes as JSON with polyline coordinates.
  - `GET /metrics`: Returns solver benchmark metrics (`metrics.json`).
  - `POST /optimize`: Accepts JSON fleet, depot coordinates, and orders; returns optimized routes, distances, and coordinates per vehicle.
  - `POST /optimize-csv`: Accepts an uploaded CSV file (such as `amazon_delivery.csv`) and returns the optimized plan JSON.
- **Interactive Streamlit Dashboard (`app (1).py`):** Configurable sidebar fleet editor, CSV upload & manual entry tabs, summary metrics, CSV/PKL downloads, and a **Folium** map.
- **Real Street Distances + OR-Tools:** Queries OSRM (`router.project-osrm.org`) and solves capacity-constrained routes with `PATH_CHEAPEST_ARC` + `GUIDED_LOCAL_SEARCH`.

## Project Structure

```text
.
├── api.py                 # FastAPI REST API server
├── app (1).py             # Streamlit web application & Folium map dashboard
├── routing_engine.py      # Shared OSRM + OR-Tools solver & plan loader
├── evaluate.py            # Benchmark script comparing OR-Tools vs baselines
├── metrics.json           # Saved benchmark evaluation report
├── requirements.txt       # Python dependencies
├── Dockerfile             # Container config for Render / Hugging Face Spaces
├── fleet_routing.ipynb    # Notebook to compute a plan offline and export fleet_plan.pkl
├── fleet_plan.pkl         # Precomputed routing plan loaded by default
├── amazon_delivery.csv    # Sample delivery dataset
└── README.md              # Project documentation
```

## Getting Started

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Run the FastAPI server

```bash
uvicorn api:app --host 0.0.0.0 --port 8002
```

- Interactive API docs: `http://localhost:8002/docs`
- Example `POST /optimize` payload:

```json
{
  "fleet": [
    { "vehicle": "Fast Motorcycle", "capacity": 5 },
    { "vehicle": "Small Van", "capacity": 10 }
  ],
  "depot": [30.0444, 31.2357],
  "orders": [
    { "order_id": "ORD-1", "lat": 30.0561, "lon": 31.2394 },
    { "order_id": "ORD-2", "lat": 30.0626, "lon": 31.2497 }
  ]
}
```

### 3. Run the Streamlit UI (Optional)

```bash
streamlit run "app (1).py"
```

## Free Deployment

You can host this API for free on either **Render** or **Hugging Face Spaces**:

- **Render (Free Web Service, 512 MB RAM):**
  1. Connect this GitHub repository on https://render.com (`New` -> `Web Service`).
  2. Set **Build Command:** `pip install -r requirements.txt`
  3. Set **Start Command:** `uvicorn api:app --host 0.0.0.0 --port $PORT`
- **Hugging Face Spaces (Free Docker Space, 16 GB RAM):**
  1. Create a **Docker** Space on https://huggingface.co/spaces and push this repo (uses the included `Dockerfile`).

> **Note:** Optimizing new orders calls the public OSRM server (`http://router.project-osrm.org/table/v1/driving/...`), so an active internet connection is required for `/optimize` and `/optimize-csv`.

## Model Efficiency & Benchmark Results

Evaluated via `python evaluate.py --stores 5 --orders 15` on the 5 largest single-store clusters in `amazon_delivery.csv` (75 real orders total, default 3-vehicle fleet):

| Metric | Value |
| --- | --- |
| **Constraint Feasibility Rate** | **100.0%** (5/5 stores, 100% orders delivered within capacity) |
| **OR-Tools Total Distance** | **297.22 km** |
| **Sequential Assignment Baseline** | 968.98 km (**69.33% distance saved**) |
| **Greedy Nearest-Neighbor Baseline** | 321.68 km (**7.60% distance saved**, up to 14.43% on individual stores) |
| **Avg End-to-End Latency (OSRM + OR-Tools)** | **2,432.18 ms** |

*(CVRP is a combinatorial optimization solver rather than a classifier; effectiveness is measured by constraint feasibility and distance reduction against routing baselines.)*
