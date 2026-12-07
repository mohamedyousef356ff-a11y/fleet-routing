# Fleet Delivery Routing (`fleet-routing`)

A Capacitated Vehicle Routing Problem (CVRP) solver and interactive map dashboard built with **Google OR-Tools**, **OSRM**, **Folium**, and **Streamlit**. It assigns delivery orders to a configurable mixed fleet and visualizes optimized routes on an interactive map.

## Features

- **Configurable Fleet:** Add, edit, or remove vehicles and order capacities in the sidebar (defaults: `Fast Motorcycle` (5), `Small Van` (10), `Large Van` (20)).
- **Flexible Order Input:**
  - **CSV Upload:** Upload an orders CSV (such as `amazon_delivery.csv`), map latitude/longitude and optional order ID columns, choose how many orders to route (up to 100), and auto-detect or enter depot coordinates.
  - **Manual Entry:** Edit orders and depot coordinates directly in an interactive table.
- **Real Street Distance Matrix:** Queries the OSRM driving table API (`router.project-osrm.org`) to compute pairwise street distances between the depot and delivery stops.
- **OR-Tools Optimization:** Solves the capacity-constrained routing problem with `PATH_CHEAPEST_ARC` and `GUIDED_LOCAL_SEARCH` (2-second search limit in the web app).
- **Interactive Dashboard & Map:** Displays summary metrics (`Total Orders`, `Active Vehicles`, `Total Distance`), per-vehicle route filtering, an interactive **Folium** map (`CartoDB positron`) with color-coded routes and stops, and exports for both `.csv` and `.pkl` plans.
- **Preloaded Startup Plan:** Automatically loads `fleet_plan.pkl` on startup if present.

## Project Structure

```text
.
├── app (1).py            # Streamlit web application & Folium map dashboard
├── fleet_routing.ipynb   # Notebook to compute a plan offline and export fleet_plan.pkl
├── fleet_plan.pkl        # Precomputed routing plan loaded by default on startup
├── amazon_delivery.csv   # Sample delivery dataset
├── requirements.txt      # Python dependencies
└── README.md             # Project documentation
```

## Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/mohamedyousef356ff-a11y/fleet-routing.git
cd fleet-routing
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Run the Streamlit app

```bash
streamlit run "app (1).py"
```

> **Note:** Computing new routes calls the public OSRM routing server (`http://router.project-osrm.org/table/v1/driving/...`), so an active internet connection is required when optimizing new CSV or manual orders.

## Generating a New Default Plan Offline

Run `fleet_routing.ipynb` to load `amazon_delivery.csv`, compute the OSRM distance matrix, solve with OR-Tools, and regenerate `fleet_plan.pkl`.
