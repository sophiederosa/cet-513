import geopandas as gpd
import matplotlib.pyplot as plt
import contextily as cx
import requests
import numpy as np
import pandas as pd
import argparse

from shapely.geometry import Point
from shapely.geometry import LineString

from ortools.constraint_solver import routing_enums_pb2
from ortools.constraint_solver import pywrapcp

# ----------------------------------
# USER PARAMETERS
# ----------------------------------

DEPOT_LAT = 47.564278
DEPOT_LON = -122.337214



NUM_VEHICLES = 3
VEHICLE_CAPACITY = 60

DEPOT_INDEX = 0

OSRM_URL = "http://localhost:5001"

METERS_TO_MILES = 0.000621371

# ----------------------------------
# COMMAND LINE ARGUMENTS
# ----------------------------------

parser = argparse.ArgumentParser()

parser.add_argument(
    "--quiet",
    action="store_true",
    help="Suppress display of plots"
)

args = parser.parse_args()

QUIET = args.quiet

def save_and_show_plot(filename):

    plt.tight_layout()

    plt.savefig(
        filename,
        dpi=300,
        bbox_inches="tight"
    )

    if not QUIET:
        plt.show()

    plt.close()

# ----------------------------------
# DEPOT
# ----------------------------------

depot = gpd.GeoDataFrame(
    [{"geometry": Point(DEPOT_LON, DEPOT_LAT)}],
    crs="EPSG:4326"
)

# ----------------------------------
# READ DATA
# ----------------------------------

vehicle_path = "data/vehicle_locations.shp"
zone_path = "data/zones.shp"

gdf = gpd.read_file(vehicle_path)
zones_gdf = gpd.read_file(zone_path)

# ----------------------------------
# SET CRS
# ----------------------------------

if gdf.crs is None:
    gdf = gdf.set_crs(epsg=4326)

if zones_gdf.crs is None:
    zones_gdf = zones_gdf.set_crs(epsg=4326)

# ----------------------------------
# REPROJECT TO UTM 10N
# ----------------------------------

gdf_proj = gdf.to_crs(epsg=32610)
zones_gdf_proj = zones_gdf.to_crs(epsg=32610)

# ----------------------------------
# PLOT 1 - ALL SCOOTERS
# ----------------------------------

fig, ax = plt.subplots(figsize=(12, 12))

gdf_proj.plot(
    ax=ax,
    color="steelblue",
    markersize=2,
    alpha=0.5
)

cx.add_basemap(
    ax,
    crs=gdf_proj.crs,
    source=cx.providers.Esri.WorldGrayCanvas
)

ax.set_title("All Scooter Locations")
ax.set_axis_off()

save_and_show_plot("outputs/all_scooters.png")

# ----------------------------------
# CREATE ZONE BOUNDARIES
# ----------------------------------

zone_polygons = (
    zones_gdf_proj
    .groupby("Area")["geometry"]
    .apply(lambda x: x.union_all().convex_hull)
    .reset_index()
)

zone_polygons = gpd.GeoDataFrame(
    zone_polygons,
    geometry="geometry",
    crs=zones_gdf_proj.crs
)

# ----------------------------------
# PLOT 2 - ALL EQUITY ZONES
# ----------------------------------

fig, ax = plt.subplots(figsize=(12, 12))

zone_polygons.boundary.plot(
    ax=ax,
    linewidth=2
)

gdf_proj.plot(
    ax=ax,
    color="deepskyblue",
    markersize=4,
    alpha=0.5
)

cx.add_basemap(
    ax,
    crs=gdf_proj.crs,
    source=cx.providers.Esri.WorldGrayCanvas
)

ax.set_title("Scooters Within All Equity Zones")
ax.set_axis_off()

save_and_show_plot(
    "outputs/all_scooters_within_zones.png"
)

# ----------------------------------
# FILTER TO E2
# ----------------------------------

CBD_AREA = "E2"

cbd_gdf = zones_gdf_proj[
    zones_gdf_proj["Area"] == CBD_AREA
].copy()

# ----------------------------------
# SAMPLE FLEET
# ----------------------------------

sample_fraction = 0.121

cbd_sample = cbd_gdf.sample(
    frac=sample_fraction,
    random_state=42
)

print(f"CBD scooters: {len(cbd_gdf)}")
print(f"Sampled scooters: {len(cbd_sample)}")

# ----------------------------------
# CREATE E2 BOUNDARY
# ----------------------------------

cbd_boundary = gpd.GeoDataFrame(
    {
        "Area": [CBD_AREA],
        "geometry": [cbd_gdf.geometry.union_all().convex_hull]
    },
    crs=cbd_gdf.crs
)

# ----------------------------------
# PLOT 3 - THINNED FLEET
# ----------------------------------

fig, ax = plt.subplots(figsize=(12, 12))

cbd_boundary.boundary.plot(
    ax=ax,
    color="black",
    linewidth=2
)

cbd_sample.plot(
    ax=ax,
    color="deepskyblue",
    markersize=12,
    alpha=0.8
)

cx.add_basemap(
    ax,
    crs=cbd_sample.crs,
    source=cx.providers.Esri.WorldGrayCanvas
)

ax.set_title(
    f"CBD Scooter Sample ({sample_fraction:.1%} of Fleet)"
)

ax.set_axis_off()

save_and_show_plot(
    "outputs/cbd_sample.png"
)

# ----------------------------------
# CONVERT SAMPLE TO WGS84
# ----------------------------------

cbd_sample_wgs84 = cbd_sample.to_crs(epsg=4326)

# ----------------------------------
# ADD DEPOT TO NETWORK
# NODE 0 = DEPOT
# ----------------------------------

all_locations = gpd.GeoDataFrame(
    pd.concat(
        [depot, cbd_sample_wgs84],
        ignore_index=True
    ),
    crs="EPSG:4326"
)

# ----------------------------------
# DEMANDS - each scooter is 1 demand
# ----------------------------------

demands = [0] + [1] * len(cbd_sample)

# ----------------------------------
# BUILD OSRM REQUEST
# ----------------------------------

coord_string = ";".join(
    f"{geom.x},{geom.y}"
    for geom in all_locations.geometry
)

response = requests.get(
    f"{OSRM_URL}/table/v1/driving/{coord_string}",
    params={
        "annotations": "duration,distance"
    }
)

response.raise_for_status()

osrm_result = response.json()

# ----------------------------------
# MATRICES
# ----------------------------------

duration_matrix = np.array(
    osrm_result["durations"]
)

distance_matrix = np.array(
    osrm_result["distances"]
)

print(
    "Duration matrix shape:",
    duration_matrix.shape
)

print(
    "Distance matrix shape:",
    distance_matrix.shape
)

# ----------------------------------
# SAVE MATRICES
# ----------------------------------

np.savetxt(
    "outputs/osrm_duration_matrix.csv",
    duration_matrix,
    delimiter=","
)

np.savetxt(
    "outputs/osrm_distance_matrix.csv",
    distance_matrix,
    delimiter=","
)

# ----------------------------------
# BUILD OR-TOOLS MODEL
# ----------------------------------

dist_matrix_int = distance_matrix.astype(
    int
).tolist()

manager = pywrapcp.RoutingIndexManager(
    len(dist_matrix_int),
    NUM_VEHICLES,
    DEPOT_INDEX
)

routing = pywrapcp.RoutingModel(
    manager
)

# ----------------------------------
# DISTANCE CALLBACK
# ----------------------------------

def distance_callback(from_index, to_index):

    from_node = manager.IndexToNode(
        from_index
    )

    to_node = manager.IndexToNode(
        to_index
    )

    return dist_matrix_int[from_node][to_node]


transit_callback_index = (
    routing.RegisterTransitCallback(
        distance_callback
    )
)

routing.SetArcCostEvaluatorOfAllVehicles(
    transit_callback_index
)

# ----------------------------------
# DEMAND CALLBACK
# ----------------------------------

def demand_callback(from_index):

    node = manager.IndexToNode(
        from_index
    )

    return demands[node]


demand_callback_index = (
    routing.RegisterUnaryTransitCallback(
        demand_callback
    )
)

routing.AddDimensionWithVehicleCapacity(
    demand_callback_index,
    0,
    [VEHICLE_CAPACITY] * NUM_VEHICLES,
    True,
    "Capacity"
)

# ----------------------------------
# SOLVER PARAMETERS
# ----------------------------------

search_parameters = (
    pywrapcp.DefaultRoutingSearchParameters()
)

search_parameters.first_solution_strategy = (
    routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
)

search_parameters.time_limit.seconds = 60

# ----------------------------------
# SOLVE VRP
# ----------------------------------

print("\nSolving VRP...\n")

solution = routing.SolveWithParameters(
    search_parameters
)

# ----------------------------------
# REPORT RESULTS
# ----------------------------------

if solution:

    total_miles = 0

    vehicle_routes = []

    for vehicle_id in range(NUM_VEHICLES):

        index = routing.Start(vehicle_id)

        vehicle_distance = 0

        route_nodes = []

        while not routing.IsEnd(index):

            node = manager.IndexToNode(index)

            route_nodes.append(node)

            previous_index = index

            index = solution.Value(
                routing.NextVar(index)
            )

            vehicle_distance += (
                routing.GetArcCostForVehicle(
                    previous_index,
                    index,
                    vehicle_id
                )
            )

        route_nodes.append(
            manager.IndexToNode(index)
        )

        vehicle_routes.append(
            route_nodes
        )

        miles = (
            vehicle_distance
            * METERS_TO_MILES
        )

        total_miles += miles

        print(
            f"Vehicle {vehicle_id + 1}"
            f" | Stops: {len(route_nodes) - 2}"
            f" | Distance: {miles:.2f} miles"
        )

    print(
        f"\nTotal Fleet Miles: "
        f"{total_miles:.2f}"
    )

else:

    print("No solution found.")

# ----------------------------------
# BUILD ROUTE GEOMETRIES FROM
# OPTIMIZED VRP SOLUTION
# ----------------------------------

route_gdfs = []

route_colors = [
    "red",
    "blue",
    "green",
    "orange",
    "purple",
    "brown",
    "black"
]

for vehicle_id, route_nodes in enumerate(vehicle_routes):

    # Skip unused vehicles
    if len(route_nodes) <= 2:
        continue

    # Build coordinate string in optimized order
    route_coord_string = ";".join(
        f"{all_locations.geometry.iloc[node].x},"
        f"{all_locations.geometry.iloc[node].y}"
        for node in route_nodes
    )

    route_response = requests.get(
        f"{OSRM_URL}/route/v1/driving/{route_coord_string}",
        params={
            "overview": "full",
            "geometries": "geojson"
        }
    )

    route_response.raise_for_status()

    route_data = route_response.json()

    route_geom = (
        route_data["routes"][0]["geometry"]
    )

    route_line = LineString(
        route_geom["coordinates"]
    )

    route_gdf = gpd.GeoDataFrame(
        {
            "vehicle": [vehicle_id + 1]
        },
        geometry=[route_line],
        crs="EPSG:4326"
    )

    route_gdfs.append(route_gdf)

# ----------------------------------
# PLOT OPTIMIZED VRP ROUTES
# ----------------------------------

fig, ax = plt.subplots(
    figsize=(14, 14)
)

# Scooters
cbd_sample.plot(
    ax=ax,
    color="lightgray",
    markersize=15,
    alpha=0.7,
    zorder=2
)

# Depot
depot_proj = depot.to_crs(
    cbd_sample.crs
)

depot_proj.plot(
    ax=ax,
    color="yellow",
    edgecolor="black",
    marker="*",
    markersize=300,
    zorder=5
)

# Plot each vehicle route
for i, route_gdf in enumerate(route_gdfs):

    route_proj = route_gdf.to_crs(
        cbd_sample.crs
    )

    route_proj.plot(
        ax=ax,
        color=route_colors[
            i % len(route_colors)
        ],
        linewidth=3,
        alpha=0.9,
        label=f"Vehicle {i+1}",
        zorder=4
    )

cx.add_basemap(
    ax,
    crs=cbd_sample.crs,
    source=cx.providers.Esri.WorldGrayCanvas
)

ax.legend()

ax.set_title(
    f"VRP Solution ({NUM_VEHICLES} Vehicles)"
)

ax.set_axis_off()

save_and_show_plot("outputs/vrp_solution.png")