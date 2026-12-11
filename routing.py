"""
Routing logic for the Delhi Traffic Evaluator, kept free of Streamlit so it
can be imported and tested on its own. code.py wraps these with caching.
"""
import networkx as nx
import pandas as pd


# =====================================================
# Calculate trip time + build averaged dataframe
# =====================================================
def build_avg_df(df: pd.DataFrame):
    df = df.copy()
    df["trip_time_minutes"] = (
        df["distance_km"] / df["average_speed_kmph"]
    ) * 60

    avg_df = (
        df.groupby(
            [
                "start_area",
                "end_area",
                "day_of_week",
                "weather_condition",
                "traffic_density_level",
                "time_of_day",
            ],
            as_index=False,
        )
        .agg(avg_time=("trip_time_minutes", "mean"))
    )
    return avg_df


# =====================================================
# Assign integer IDs to every area
# =====================================================
def build_area_ids(avg_df: pd.DataFrame):
    areas = sorted(
        set(avg_df["start_area"]).union(set(avg_df["end_area"]))
    )
    area_to_id = {area: idx for idx, area in enumerate(areas)}
    id_to_area = {idx: area for area, idx in area_to_id.items()}
    return area_to_id, id_to_area


# =====================================================
# Create graphs (one per condition combination)
# =====================================================
GROUP_COLUMNS = [
    "day_of_week",
    "traffic_density_level",
    "time_of_day",
    "weather_condition",
]


def build_graphs(avg_df: pd.DataFrame, area_to_id: dict):
    graphs = {}
    for key, group in avg_df.groupby(GROUP_COLUMNS):
        G = nx.DiGraph()
        # Add all vertices
        for area, idx in area_to_id.items():
            G.add_node(idx, name=area)
        # Add weighted edges
        for _, row in group.iterrows():
            u = area_to_id[row["start_area"]]
            v = area_to_id[row["end_area"]]
            G.add_edge(u, v, weight=row["avg_time"])
        graphs[key] = G
    return graphs


# =====================================================
# Helpers for the frontend
# =====================================================
def path_total_time(G, path):
    return sum(G[path[i]][path[i + 1]]["weight"] for i in range(len(path) - 1))


def path_label(path, id_to_area):
    return " → ".join(id_to_area[n] for n in path)


def conditions_matched(key, requested_key):
    """How many of the four trip conditions two graph keys share."""
    return sum(a == b for a, b in zip(key, requested_key))


def find_best_available_graph(graphs, source, target, requested_key=None):
    """
    Scan every condition-graph for one that actually contains a path
    between source and target, so there is always a route to show even
    if the exact selected conditions have no data or no connectivity.

    Graphs are ranked by how many conditions they share with the ones the
    user asked for (most first), then by shortest travel time. Without this,
    the fallback always picked the fastest conditions overall (e.g. a clear,
    low-traffic night), which says little about the trip the user asked for.

    Returns (key, G, shortest_path, shortest_time) or (None, None, None, None)
    if no graph connects the two areas at all.
    """
    best = None  # (rank, key, G, path, time)
    for key, G in graphs.items():
        if source not in G or target not in G:
            continue
        try:
            p = nx.shortest_path(G, source=source, target=target, weight="weight")
        except nx.NetworkXNoPath:
            continue
        t = path_total_time(G, p)
        matched = conditions_matched(key, requested_key) if requested_key else 0
        rank = (-matched, t)
        if best is None or rank < best[0]:
            best = (rank, key, G, p, t)
    if best is None:
        return None, None, None, None
    _, key, G, p, t = best
    return key, G, p, t


def find_all_paths(G, source, target, max_paths=25):
    """
    Return the max_paths fastest simple paths, in order of total time.

    Uses Yen's k-shortest-paths algorithm (nx.shortest_simple_paths), which
    yields paths in increasing weight order. The previous version enumerated
    the first 2,000 simple paths in DFS order and sorted those, so on a dense
    graph the "fastest alternatives" could miss genuinely faster routes.
    """
    paths = []
    try:
        for p in nx.shortest_simple_paths(G, source, target, weight="weight"):
            paths.append((p, path_total_time(G, p)))
            if len(paths) >= max_paths:
                break
    except (nx.NodeNotFound, nx.NetworkXNoPath):
        return []
    return paths
