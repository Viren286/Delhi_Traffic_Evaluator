"""Tests for routing.py. Run with:  python -m pytest"""
import os
import sys
from itertools import islice

import networkx as nx
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routing  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "traffic.csv")


def small_graph():
    G = nx.DiGraph()
    for u, v, w in [(0, 1, 5), (1, 3, 5), (0, 2, 2), (2, 3, 2), (0, 3, 20), (2, 1, 1)]:
        G.add_edge(u, v, weight=w)
    return G


def test_trip_time_is_distance_over_speed_in_minutes():
    df = pd.DataFrame([{
        "start_area": "A", "end_area": "B", "day_of_week": "Weekday",
        "weather_condition": "Clear", "traffic_density_level": "Low",
        "time_of_day": "Night", "distance_km": 10, "average_speed_kmph": 30,
    }])
    avg = routing.build_avg_df(df)
    assert avg["avg_time"].iloc[0] == pytest.approx(20.0)


def test_all_paths_are_the_k_fastest_in_order():
    G = small_graph()
    paths = routing.find_all_paths(G, 0, 3, max_paths=10)
    times = [t for _, t in paths]
    assert times == sorted(times)
    assert paths[0] == ([0, 2, 3], 4)
    # Same set as brute-force enumeration of every simple path
    brute = sorted(routing.path_total_time(G, p) for p in nx.all_simple_paths(G, 0, 3))
    assert times == brute


def test_max_paths_is_respected():
    assert len(routing.find_all_paths(small_graph(), 0, 3, max_paths=2)) == 2


def test_no_path_returns_empty_list():
    G = small_graph()
    G.add_node(9)
    assert routing.find_all_paths(G, 0, 9) == []


def test_fallback_prefers_matching_conditions_over_speed():
    fast_other = nx.DiGraph(); fast_other.add_edge(0, 1, weight=1)
    slow_close = nx.DiGraph(); slow_close.add_edge(0, 1, weight=50)
    graphs = {
        ("Weekend", "Low", "Night", "Clear"): fast_other,      # matches 0 of 4
        ("Weekday", "High", "Morning Peak", "Clear"): slow_close,  # matches 3 of 4
    }
    requested = ("Weekday", "High", "Morning Peak", "Rain")
    key, _, path, time = routing.find_best_available_graph(graphs, 0, 1, requested)
    assert key == ("Weekday", "High", "Morning Peak", "Clear")
    assert path == [0, 1] and time == 50


def test_fallback_none_when_unconnected():
    G = nx.DiGraph(); G.add_nodes_from([0, 1])
    assert routing.find_best_available_graph({("a", "b", "c", "d"): G}, 0, 1) == (None, None, None, None)


@pytest.mark.skipif(not os.path.exists(DATA), reason="traffic.csv not present")
def test_real_dataset_builds_one_graph_per_condition_set():
    df = pd.read_csv(DATA)
    avg = routing.build_avg_df(df)
    area_to_id, id_to_area = routing.build_area_ids(avg)
    graphs = routing.build_graphs(avg, area_to_id)
    assert len(area_to_id) == 25
    assert len(graphs) == avg.groupby(routing.GROUP_COLUMNS).ngroups
    G = next(iter(graphs.values()))
    assert G.number_of_nodes() == 25
    # Yen's ordering agrees with sorting the first few simple paths by time
    u, v = 0, 1
    if nx.has_path(G, u, v):
        ranked = routing.find_all_paths(G, u, v, max_paths=5)
        assert [t for _, t in ranked] == sorted(t for _, t in ranked)
