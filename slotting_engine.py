"""
Warehouse Slotting Engine: generates product_positions for different slotting strategies.
Uses produits_coords_final.csv, all_orders.csv, and all_specifics.csv.
"""

import sys
import random
import pandas as pd
from collections import Counter
from itertools import combinations
try:
    from warehouse_sim import get_location_distance
except ImportError:
    get_location_distance = None


def compute_market_basket_metrics(df, min_support_threshold=0.001):
    """
    Computes Support, Confidence, and Lift for product pairs.

    Args:
        df: Pandas DataFrame with columns 'order_number', 'specific_nsn'.
        min_support_threshold: Minimum fraction of total orders for an item to be included (avoids OOM).
    """
    print("1. Extracting relevant columns and cleaning data..", file=sys.stderr)
    df_subset = df[["order_number", "specific_nsn"]].drop_duplicates().dropna()

    total_orders = df_subset["order_number"].nunique()
    print(f"Total unique orders: {total_orders}", file=sys.stderr)

    print("2. Calculating Support for individual items (Support A)..", file=sys.stderr)
    item_counts = df_subset["specific_nsn"].value_counts().to_dict()

    min_count_required = max(1, int(total_orders * min_support_threshold))
    valid_items = {item for item, count in item_counts.items() if count >= min_count_required}
    df_subset = df_subset[df_subset["specific_nsn"].isin(valid_items)]

    print("3. Grouping items by order..", file=sys.stderr)
    baskets = df_subset.groupby("order_number")["specific_nsn"].apply(list)

    print("4. Counting co-occurrences (Support A & B)..", file=sys.stderr)
    pair_counts = Counter()
    for basket in baskets:
        basket = sorted(basket)
        for pair in combinations(basket, 2):
            pair_counts[pair] += 1

    print("5. Calculating Confidence and Lift..", file=sys.stderr)
    results = []
    for (item_a, item_b), count_ab in pair_counts.items():
        count_a = item_counts[item_a]
        count_b = item_counts[item_b]
        support_a = count_a / total_orders
        support_b = count_b / total_orders
        support_ab = count_ab / total_orders
        conf_a_to_b = support_ab / support_a if support_a else 0
        conf_b_to_a = support_ab / support_b if support_b else 0
        lift = support_ab / (support_a * support_b) if (support_a * support_b) else 0
        results.append({
            "Product_A": item_a,
            "Product_B": item_b,
            "Support_A": support_a,
            "Support_B": support_b,
            "Support_AB": support_ab,
            "Confidence_A_to_B": conf_a_to_b,
            "Confidence_B_to_A": conf_b_to_a,
            "Lift": lift,
        })

    print("Done. Converting to DF..", file=sys.stderr)
    results_df = pd.DataFrame(results)
    return results_df.sort_values(by="Lift", ascending=False)


def _load_base_coords(path: str) -> tuple[dict, list]:
    """Load base product_positions and list of unique locations. (Prefer CSV then Excel)"""
    if path.endswith(".csv"):
        df = pd.read_csv(path)
    else:
        df = pd.read_excel(path)
    df = df.dropna(subset=["specific_nsn", "row", "column", "floor"])
    df["specific_nsn"] = df["specific_nsn"].astype(str).str.strip()
    product_positions = {
        row["specific_nsn"]: (int(row["row"]), int(row["column"]), int(row["floor"]))
        for _, row in df.iterrows()
    }
    #locations = list(set((int(r["row"]), int(r["column"]), int(r["floor"])) for _, r in df.iterrows()))
    locations = list(product_positions.values())
    return product_positions, locations


def _load_orders(path: str) -> pd.DataFrame:
    """Load orders. Uses order_number, specific_nsn; optional order_entry_date for yearly frequency."""
    if path.endswith(".csv"):
        df = pd.read_csv(path, low_memory=False)
        cols = [c for c in ["order_number", "specific_nsn", "order_entry_date"] if c in df.columns]
        df = df[cols].copy()
        if "order_number" in df.columns:
            df["order_number"] = df["order_number"].astype(str)
        if "specific_nsn" in df.columns:
            df["specific_nsn"] = df["specific_nsn"].astype(str)
        return df
    df = pd.read_excel(path)
    cols = [c for c in ["order_number", "specific_nsn", "order_entry_date"] if c in df.columns]
    return df[cols].copy()


def _load_specifics(path: str) -> pd.DataFrame:
    """Load product specifics (weight, etc.)."""
    if path.endswith(".csv"):
        return pd.read_csv(path, dtype={"specific_nsn": str})
    return pd.read_excel(path)


def _yearly_frequency(df_orders: pd.DataFrame, placeholder: float = 0.0001) -> dict:
    """Order count per item; normalized by years if date column exists; zero -> placeholder."""
    df_orders = df_orders.dropna(subset=["specific_nsn"])
    df_orders["specific_nsn"] = df_orders["specific_nsn"].astype(str).str.strip()
    count_per_item = df_orders.groupby("specific_nsn")["order_number"].nunique().to_dict()
    years = 1.0
    if "order_entry_date" in df_orders.columns:
        df_orders["order_entry_date"] = pd.to_datetime(df_orders["order_entry_date"], errors="coerce")
        span = df_orders["order_entry_date"].max() - df_orders["order_entry_date"].min()
        if pd.notna(span) and span.days > 0:
            years = span.days / 365.25
    freq = {item: (c / years) if years else c for item, c in count_per_item.items()}
    return freq


def get_product_positions(
    strategy: str,
    base_coords_path: str = "produits_coords_final.csv",
    all_orders_path: str = "all_orders.csv",
    all_specifics_path: str = "all_specifics.csv",
) -> dict:
    """
    Return product_positions dict { specific_nsn -> (row, column, floor) } for the given strategy.
    Strategies: "current", "random", "woi", "cslap", "golden_zone", "cbs".
    """
    product_positions, locations = _load_base_coords(base_coords_path)
    items = list(product_positions.keys())

    if strategy == "current":
        return product_positions

    if strategy == "random":
        items_shuf = items.copy()
        locs_shuf = locations.copy()
        random.shuffle(items_shuf)
        random.shuffle(locs_shuf)
        return dict(zip(items_shuf, locs_shuf))

    # Load orders and specifics for frequency/weight/affinity
    try:
        df_orders = _load_orders(all_orders_path)
    except Exception as e:
        print(f"Could not load orders from {all_orders_path}: {e}", file=sys.stderr)
        return product_positions
    try:
        df_spec = _load_specifics(all_specifics_path)
        df_spec["specific_nsn"] = df_spec["specific_nsn"].astype(str).str.strip()
    except Exception as e:
        print(f"Could not load specifics from {all_specifics_path}: {e}", file=sys.stderr)
        df_spec = pd.DataFrame()

    freq = _yearly_frequency(df_orders)
    for it in items:
        freq.setdefault(it, 0.0001)
    # Sort items by frequency (high first)
    items_by_freq = sorted(items, key=lambda x: freq.get(x, 0), reverse=True)

    if strategy == "woi":
        if get_location_distance is None:
            raise ValueError("Strategy requires warehouse_sim.get_location_distance which failed to import")
        weights = {}
        if not df_spec.empty and "weight" in df_spec.columns:
            for _, r in df_spec.iterrows():
                sn = str(r["specific_nsn"]).strip()
                try:
                    weights[sn] = float(r["weight"]) if pd.notna(r["weight"]) else 1.0
                except (TypeError, ValueError):
                    weights[sn] = 1.0
        for it in items:
            weights.setdefault(it, 1.0)
        # WOI = weight / frequency; low WOI -> place close
        woi = {it: weights[it] / max(freq[it], 0.0001) for it in items}
        items_sorted = sorted(items, key=lambda x: woi[x])
        locations_with_dist = [(loc, get_location_distance(loc[0], loc[1], loc[2])) for loc in locations]
        locations_sorted = [loc for loc, _ in sorted(locations_with_dist, key=lambda x: x[1])]
        return dict(zip(items_sorted, locations_sorted))

    if strategy == "golden_zone":
        # Floors 2 and 3 = Golden Zone belt of picker(fastest pick times)
        golden_locs = [loc for loc in locations if loc[2] in (2, 3)]
        other_locs = [loc for loc in locations if loc[2] not in (2, 3)]
        n_golden = len(golden_locs)
        high_freq = items_by_freq[:n_golden]
        low_freq = items_by_freq[n_golden:]
        random.shuffle(golden_locs)
        random.shuffle(other_locs)
        out = dict(zip(high_freq, golden_locs))
        out.update(dict(zip(low_freq, other_locs)))
        return out

    if strategy == "cbs":
        if get_location_distance is None:
            raise ValueError("Strategy requires warehouse_sim.get_location_distance which failed to import")
        n = len(items)
        n_a = max(1, int(n * 0.30))
        class_a = items_by_freq[:n_a]
        class_b = items_by_freq[n_a:]
        locations_with_dist = [(loc, get_location_distance(loc[0], loc[1], loc[2])) for loc in locations]
        locations_sorted = sorted(locations_with_dist, key=lambda x: x[1])
        n_close = max(1, int(len(locations) * 0.30))
        zone_a = [loc for loc, _ in locations_sorted[:n_close]]
        zone_b = [loc for loc, _ in locations_sorted[n_close:]]
        random.shuffle(zone_a)
        random.shuffle(zone_b)
        out = dict(zip(class_a, zone_a))
        out.update(dict(zip(class_b, zone_b)))
        return out

    if strategy == "cslap":
            # CSLAP: high-Lift pairs sorted by Support -> placed in closest neighboring slots.
            # Remaining items placed by individual frequency.
            if get_location_distance is None:
                raise ValueError("Strategy 'cslap' now requires warehouse_sim.get_location_distance for distance-based sorting")
                
            try:
                affinity_df = compute_market_basket_metrics(df_orders, min_support_threshold=0.001)
            except Exception as e:
                print(f"Computation of affinity of pairs for CSLAP failed: {e}", file=sys.stderr)
                affinity_df = pd.DataFrame()
                
            assigned_items = set()
            out = {}
            
            locations_with_dist = [(loc, get_location_distance(loc[0], loc[1], loc[2])) for loc in locations]
            remaining_locs = [loc for loc, dist in sorted(locations_with_dist, key=lambda x: x[1])]
            
            if not affinity_df.empty and "Lift" in affinity_df.columns:
                high_lift = affinity_df[affinity_df["Lift"] > 1].sort_values(by="Support_AB", ascending=False).head(500)
                
                for _, row in high_lift.iterrows():
                    a, b = str(row["Product_A"]).strip(), str(row["Product_B"]).strip()
                    if a not in items or b not in items or a in assigned_items or b in assigned_items:
                        continue
                    placed = False
                    for loc1 in remaining_locs:
                        r1, c1, f1 = loc1
                        
                        # Define what makes a slot physically neighboring (= same floor, next row OR next column)
                        neighbors = [
                            (r1, c1 + 1, f1), (r1, c1 - 1, f1),
                            (r1 + 1, c1, f1), (r1 - 1, c1, f1)
                        ]
                        
                        # Look for the first valid neighbor that hasn't been used yet
                        valid_neighbor = None
                        for n in neighbors:
                            if n in remaining_locs:
                                valid_neighbor = n
                                break
                        
                        if valid_neighbor:
                            loc2 = valid_neighbor
                            out[a], out[b] = loc1, loc2
                            assigned_items.add(a)
                            assigned_items.add(b)
                            remaining_locs.remove(loc1)
                            remaining_locs.remove(loc2)
                            placed = True
                            break # Move on to next pair
            
            # Place remaining items by individual frequency
            remaining = [i for i in items_by_freq if i not in assigned_items]
            remaining_locs_with_dist = [(loc, get_location_distance(loc[0], loc[1], loc[2])) for loc in remaining_locs]
            remaining_locs_sorted = [loc for loc, dist in sorted(remaining_locs_with_dist, key=lambda x: x[1])]
        
            out.update(dict(zip(remaining, remaining_locs_sorted)))
            
            return out

    return product_positions
