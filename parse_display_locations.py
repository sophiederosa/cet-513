import geopandas as gpd
import matplotlib.pyplot as plt
import contextily as cx

# ----------------------------------
# Read data
# ----------------------------------

vehicle_path = "data/vehicle_locations.shp"
zone_path = "data/zones.shp"

gdf = gpd.read_file(vehicle_path)
zones_gdf = gpd.read_file(zone_path)

# ----------------------------------
# Set CRS
# ----------------------------------

if gdf.crs is None:
    gdf = gdf.set_crs(epsg=4326)

if zones_gdf.crs is None:
    zones_gdf = zones_gdf.set_crs(epsg=4326)

# ----------------------------------
# Reproject to UTM Zone 10N
# ----------------------------------

gdf_proj = gdf.to_crs(epsg=32610)
zones_gdf_proj = zones_gdf.to_crs(epsg=32610)

# ----------------------------------
# Create area boundaries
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
# Filter to Central Business District
# ----------------------------------

CBD_AREA = "E2"

cbd_gdf = zones_gdf_proj[
    zones_gdf_proj["Area"] == CBD_AREA
].copy()

# ----------------------------------
# Randomly select 12.1% of fleet
# ----------------------------------

sample_fraction = 0.121

cbd_sample = cbd_gdf.sample(
    frac=sample_fraction,
    random_state=42
)

print(f"CBD scooters: {len(cbd_gdf)}")
print(f"Sampled scooters: {len(cbd_sample)}")

# ----------------------------------
# Create CBD boundary
# ----------------------------------

cbd_boundary = gpd.GeoDataFrame(
    {
        "Area": [CBD_AREA],
        "geometry": [cbd_gdf.geometry.union_all().convex_hull]
    },
    crs=cbd_gdf.crs
)

# ----------------------------------
# Plot ONLY sampled CBD scooters
# ----------------------------------

fig, ax = plt.subplots(figsize=(12, 12))

# CBD boundary
cbd_boundary.boundary.plot(
    ax=ax,
    color="black",
    linewidth=2
)

# Sampled scooter locations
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

plt.tight_layout()
plt.savefig(
    "outputs/cbd_sample.png",
    dpi=300,
    bbox_inches="tight"
)

plt.show()