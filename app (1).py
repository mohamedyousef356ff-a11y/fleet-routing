import os
import pickle
import requests
import pandas as pd
import folium
import streamlit as st
from streamlit.components.v1 import html
from ortools.constraint_solver import routing_enums_pb2, pywrapcp

st.set_page_config(page_title="Fleet Delivery Routing", layout="wide")

VEHICLE_COLORS = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#8c564b"]

def osrm_matrix(locations):
    coords = ";".join(f"{lon},{lat}" for lat, lon in locations)
    url = f"http://router.project-osrm.org/table/v1/driving/{coords}?annotations=distance"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    return [[int(d or 0) for d in row] for row in resp.json()["distances"]]

def solve_routing(fleet, depot, stops, order_ids=None):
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

# Initialize session state
if "routing_data" not in st.session_state:
    if os.path.exists("fleet_plan.pkl"):
        with open("fleet_plan.pkl", "rb") as f:
            loaded = pickle.load(f)
        for p in loaded["plan"]:
            if "order_labels" not in p:
                p["order_labels"] = [f"Order {n}" for n in p["orders"]]
        st.session_state.routing_data = loaded
    else:
        st.session_state.routing_data = None

if "manual_orders" not in st.session_state:
    st.session_state.manual_orders = pd.DataFrame({
        "Order_ID": ["ORD-1", "ORD-2", "ORD-3"],
        "Drop_Latitude": [30.0561, 30.0626, 30.0444],
        "Drop_Longitude": [31.2394, 31.2497, 31.2357],
    })

st.title("Fleet Delivery Routing & Control Center")

# --- Sidebar: Fleet Configuration ---
st.sidebar.header("1. Fleet Settings")
default_fleet = pd.DataFrame([
    {"Vehicle": "Fast Motorcycle", "Capacity": 5},
    {"Vehicle": "Small Van", "Capacity": 10},
    {"Vehicle": "Large Van", "Capacity": 20},
])
edited_fleet_df = st.sidebar.data_editor(
    default_fleet,
    num_rows="dynamic",
    use_container_width=True,
    key="fleet_editor",
)
fleet_list = [
    (str(row["Vehicle"]), int(row["Capacity"]))
    for _, row in edited_fleet_df.dropna().iterrows()
    if int(row["Capacity"]) > 0
]

# --- Input Section: Upload CSV or Manual Entry ---
st.header("2. Orders & Depot Input")
tab_csv, tab_manual = st.tabs(["Upload CSV File", "Manual Entry"])

with tab_csv:
    uploaded_file = st.file_uploader("Upload orders CSV (e.g., amazon_delivery.csv)", type=["csv"])
    if uploaded_file is not None:
        df_csv = pd.read_csv(uploaded_file)
        st.write("Preview of uploaded file:", df_csv.head())

        cols = df_csv.columns.tolist()
        c1, c2, c3, c4 = st.columns(4)
        max_orders = c1.number_input("Number of orders to route", min_value=1, max_value=min(100, len(df_csv)), value=min(15, len(df_csv)))
        drop_lat_col = c2.selectbox("Drop Latitude column", cols, index=cols.index("Drop_Latitude") if "Drop_Latitude" in cols else 0)
        drop_lon_col = c3.selectbox("Drop Longitude column", cols, index=cols.index("Drop_Longitude") if "Drop_Longitude" in cols else 0)
        id_col = c4.selectbox("Order ID column (optional)", ["Auto-index"] + cols, index=(cols.index("Order_ID") + 1) if "Order_ID" in cols else 0)

        use_file_depot = st.checkbox("Use first row Store_Latitude / Store_Longitude as Depot", value=("Store_Latitude" in cols and "Store_Longitude" in cols))
        if use_file_depot and "Store_Latitude" in cols and "Store_Longitude" in cols:
            csv_depot = (float(df_csv["Store_Latitude"].iloc[0]), float(df_csv["Store_Longitude"].iloc[0]))
        else:
            dc1, dc2 = st.columns(2)
            csv_depot = (
                dc1.number_input("Depot Latitude", value=30.0444, format="%.6f", key="csv_dlat"),
                dc2.number_input("Depot Longitude", value=31.2357, format="%.6f", key="csv_dlon"),
            )

        if st.button("Optimize Routes from CSV", type="primary"):
            sub_df = df_csv.head(int(max_orders)).reset_index(drop=True)
            stops = list(zip(sub_df[drop_lat_col].astype(float), sub_df[drop_lon_col].astype(float)))
            order_ids = (
                sub_df[id_col].astype(str).tolist()
                if id_col != "Auto-index"
                else [f"Order {i+1}" for i in range(len(stops))]
            )
            total_cap = sum(cap for _, cap in fleet_list)
            if len(stops) > total_cap:
                st.error(f"Total orders ({len(stops)}) exceed total fleet capacity ({total_cap}). Add vehicles or increase capacity.")
            elif not fleet_list:
                st.error("Please define at least one vehicle in the sidebar.")
            else:
                with st.spinner("Calculating street distances via OSRM & optimizing routes..."):
                    try:
                        result = solve_routing(fleet_list, csv_depot, stops, order_ids)
                        if result:
                            st.session_state.routing_data = result
                            st.success("Routes optimized successfully!")
                        else:
                            st.error("No valid routing solution found.")
                    except Exception as e:
                        st.error(f"Routing error: {e}")

with tab_manual:
    mc1, mc2 = st.columns(2)
    m_depot_lat = mc1.number_input("Depot Latitude", value=30.0444, format="%.6f", key="man_dlat")
    m_depot_lon = mc2.number_input("Depot Longitude", value=31.2357, format="%.6f", key="man_dlon")

    st.write("Add, edit, or delete orders directly in the table below:")
    edited_orders = st.data_editor(
        st.session_state.manual_orders,
        num_rows="dynamic",
        use_container_width=True,
        key="orders_editor",
    )

    if st.button("Optimize Manual Orders", type="primary"):
        clean_orders = edited_orders.dropna(subset=["Drop_Latitude", "Drop_Longitude"]).reset_index(drop=True)
        stops = list(zip(clean_orders["Drop_Latitude"].astype(float), clean_orders["Drop_Longitude"].astype(float)))
        order_ids = clean_orders["Order_ID"].fillna("Order").astype(str).tolist()
        total_cap = sum(cap for _, cap in fleet_list)

        if not stops:
            st.error("Please add at least one valid order.")
        elif len(stops) > total_cap:
            st.error(f"Total orders ({len(stops)}) exceed total fleet capacity ({total_cap}).")
        elif not fleet_list:
            st.error("Please define at least one vehicle in the sidebar.")
        else:
            with st.spinner("Calculating street distances via OSRM & optimizing routes..."):
                try:
                    result = solve_routing(fleet_list, (m_depot_lat, m_depot_lon), stops, order_ids)
                    if result:
                        st.session_state.routing_data = result
                        st.success("Routes optimized successfully!")
                    else:
                        st.error("No valid routing solution found.")
                except Exception as e:
                    st.error(f"Routing error: {e}")

# --- Results Dashboard ---
data = st.session_state.routing_data
if data:
    st.divider()
    st.header("3. Optimized Fleet Plan & Map")

    total_km = sum(p["distance_km"] for p in data["plan"])
    active_vehicles = sum(1 for p in data["plan"] if p["orders"])
    m1, m2, m3 = st.columns(3)
    m1.metric("Total Orders", len(data["locations"]) - 1)
    m2.metric("Active Vehicles", f"{active_vehicles} / {len(data['fleet'])}")
    m3.metric("Total Distance", f"{round(total_km, 2)} km")

    vehicle_choices = ["All"] + [name for name, _ in data["fleet"]]
    vehicle_filter = st.selectbox("Filter by Vehicle", vehicle_choices)

    rows = []
    for p in data["plan"]:
        if vehicle_filter != "All" and p["vehicle"] != vehicle_filter:
            continue
        labels = p.get("order_labels", [f"Order {n}" for n in p["orders"]])
        route_str = " -> ".join(["Depot"] + labels + ["Depot"]) if p["orders"] else "Not used"
        rows.append({
            "Vehicle": p["vehicle"],
            "Capacity": p["capacity"],
            "Orders Count": len(p["orders"]),
            "Distance (km)": p["distance_km"],
            "Route": route_str,
        })

    plan_df = pd.DataFrame(rows)
    st.dataframe(plan_df, use_container_width=True)

    # Download options
    dl1, dl2 = st.columns(2)
    dl1.download_button(
        "Download Plan as CSV",
        data=plan_df.to_csv(index=False).encode("utf-8"),
        file_name="optimized_fleet_plan.csv",
        mime="text/csv",
    )
    dl2.download_button(
        "Download Plan Artifact (.pkl)",
        data=pickle.dumps(data),
        file_name="fleet_plan.pkl",
        mime="application/octet-stream",
    )

    # Interactive Map
    locations = data["locations"]
    depot = locations[0]
    m = folium.Map(location=depot, zoom_start=12, tiles="CartoDB positron")

    folium.Marker(
        location=depot,
        popup="Depot (Start / End)",
        tooltip="Depot",
        icon=folium.Icon(color="black", icon="home", prefix="fa"),
    ).add_to(m)

    for idx, p in enumerate(data["plan"]):
        if not p["orders"]:
            continue
        if vehicle_filter != "All" and p["vehicle"] != vehicle_filter:
            continue

        color = VEHICLE_COLORS[idx % len(VEHICLE_COLORS)]
        route_nodes = [0] + p["orders"] + [0]
        route_coords = [locations[node] for node in route_nodes]
        labels = p.get("order_labels", [f"Order {n}" for n in p["orders"]])

        folium.PolyLine(
            locations=route_coords,
            color=color,
            weight=4,
            opacity=0.85,
            tooltip=f"{p['vehicle']} ({p['distance_km']} km)",
        ).add_to(m)

        for step, (order_idx, label) in enumerate(zip(p["orders"], labels), start=1):
            lat, lon = locations[order_idx]
            folium.CircleMarker(
                location=(lat, lon),
                radius=6,
                color=color,
                fill=True,
                fill_color=color,
                fill_opacity=0.9,
                popup=f"{p['vehicle']} | Stop #{step} ({label})",
                tooltip=f"{label} ({p['vehicle']})",
            ).add_to(m)

    html(m._repr_html_(), height=550)
else:
    st.info("Upload a CSV file or enter orders manually above to generate a routing plan.")
