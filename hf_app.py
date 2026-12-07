import json
import gradio as gr
import uvicorn

from api import app as fastapi_app, OptimizeRequest, optimize


def ui_optimize(fleet_json: str, depot_lat: float, depot_lon: float, orders_json: str):
    fleet = json.loads(fleet_json)
    orders = json.loads(orders_json)
    payload = OptimizeRequest(
        fleet=fleet,
        depot=(float(depot_lat), float(depot_lon)),
        orders=orders,
    )
    return optimize(payload)


default_fleet_json = json.dumps(
    [
        {"vehicle": "Fast Motorcycle", "capacity": 5},
        {"vehicle": "Small Van", "capacity": 10},
        {"vehicle": "Large Van", "capacity": 20},
    ],
    indent=2,
)
default_orders_json = json.dumps(
    [
        {"order_id": "ORD-1", "lat": 30.0561, "lon": 31.2394},
        {"order_id": "ORD-2", "lat": 30.0626, "lon": 31.2497},
        {"order_id": "ORD-3", "lat": 30.0444, "lon": 31.2357},
    ],
    indent=2,
)

with gr.Blocks(title="Fleet Delivery Routing API") as demo:
    gr.Markdown(
        "# Fleet Delivery Routing (API + UI)\n"
        "REST API endpoints are live at `/docs`, `/health`, `/default-plan`, `/metrics`, `POST /optimize`, and `POST /optimize-csv`."
    )
    with gr.Row():
        with gr.Column():
            fleet_box = gr.Code(value=default_fleet_json, language="json", label="Fleet JSON")
            d_lat = gr.Number(value=30.0444, label="Depot Latitude")
            d_lon = gr.Number(value=31.2357, label="Depot Longitude")
            orders_box = gr.Code(value=default_orders_json, language="json", label="Orders JSON")
            btn = gr.Button("Optimize Routes", variant="primary")
        with gr.Column():
            out_json = gr.JSON(label="Optimized Plan Response")
    btn.click(fn=ui_optimize, inputs=[fleet_box, d_lat, d_lon, orders_box], outputs=out_json)

fastapi_app.router.routes = [
    route for route in fastapi_app.router.routes if getattr(route, "path", None) != "/"
]
app = gr.mount_gradio_app(fastapi_app, demo, path="/")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=7860)
