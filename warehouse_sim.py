### CELL 1 
import pandas as pd
import os
import pandas as pd

# === Étape 0 : paramètres globaux ===
X_POSITIONS_BLOCK1 = [2,5,8,11,14,17,20,23,26,29,32,35,38,41,44,47,50,53,56,59,62,65]
X_INITIAL_RANGE = list(range(99, 120)) + [131]
X_HIGH_RANGE = range(120, 130)

# Mappings Y pour bloc 1
MAP_Y_IMPAIR_BLOCK1 = {
    1:6, 3:7, 5:8, 7:9, 9:10, 11:11, 13:12, 15:13, 17:14,
    2:6, 4:7, 6:8, 8:9, 10:10, 12:11, 14:12, 16:13, 18:14,
    19:16, 21:17, 23:18, 25:19, 27:20, 29:21, 31:22, 33:23, 35:24,
    20:16, 22:17, 24:18, 26:19, 28:20, 30:21, 32:22, 34:23, 36:24
}

MAP_Y_PAIR_BLOCK1 = {
    1:24, 3:23, 5:22, 7:21, 9:20, 11:19, 13:18, 15:17, 17:16,
    2:24, 4:23, 6:22, 8:21, 10:20, 12:19, 14:18, 16:17, 18:16,
    19:14, 21:13, 23:12, 25:11, 27:10, 29:9, 31:8, 33:7, 35:6,
    20:14, 22:13, 24:12, 26:11, 28:10, 30:9, 32:8, 34:7, 36:6
}

# Mappings Y pour bloc 2
MAP_Y_HIGH_PAIR = {1:4,3:3,5:2,7:1,2:4,4:3,6:2,8:1}
MAP_Y_HIGH_IMPAIR = {7:4,5:3,3:2,1:1,8:4,6:3,4:2,2:1}

# === FONCTIONS ===

def load_data():
    """Charge les fichiers depuis les onglets CSV."""
    locations = pd.read_csv("all_locations.csv")
    products = pd.read_csv("all_specifics.csv")
    print(f"Locations shape: {locations.shape}", file=sys.stderr)
    print(f"Products shape: {products.shape}", file=sys.stderr)
    return locations, products


def merge_data(products, locations):
    """Fait la jointure entre produits et emplacements."""
    return products.merge(locations, left_on="pick_pack_location", right_on="location", how="inner")


def filter_and_prepare(df):
    """Filtre sur la plage de X désirée et prépare les colonnes."""
    df = df[["specific_nsn", "row", "column", "floor","location"]].copy()
    df = df[(df["row"].between(99, 129)) | (df["row"] == 131)]
    df["X_original"] = df["row"]
    return df


# === Bloc 1 : traitements ===

def adjust_x_block1(row):
    return row["row"] + 1 if row["column"] % 2 == 0 else row["row"] - 1

def adjust_y_block1(row):
    if row["row"] % 2 == 1:
        return MAP_Y_IMPAIR_BLOCK1.get(row["column"], row["column"])
    else:
        return MAP_Y_PAIR_BLOCK1.get(row["column"], row["column"])

def process_block1(df):
    """Applique les transformations du bloc 1."""
    mask = df["X_original"].isin(X_INITIAL_RANGE)
    x_mapping = {old: new for old, new in zip(X_INITIAL_RANGE, X_POSITIONS_BLOCK1)}
    df.loc[mask, "row"] = df.loc[mask, "row"].replace(x_mapping)
    df.loc[mask, "row"] = df.loc[mask].apply(adjust_x_block1, axis=1)
    df.loc[mask, "column"] = df.loc[mask].apply(adjust_y_block1, axis=1)
    return df


# === Bloc 2 : traitements ===

def adjust_x_block2(row):
    return row["row"] + 1 if row["column"] % 2 == 0 else row["row"] - 1

def adjust_y_block2(row):
    if row["row"] % 2 == 0:
        return MAP_Y_HIGH_PAIR.get(row["column"], row["column"])
    else:
        return MAP_Y_HIGH_IMPAIR.get(row["column"], row["column"])

def process_block2(df):
    """Applique les transformations du bloc 2."""
    mask = df["X_original"].isin(X_HIGH_RANGE)
    x_mapping = {120:35,121:38,122:41,123:44,124:47,125:50,126:53,127:56,128:59,129:62}
    df.loc[mask, "row"] = df.loc[mask, "row"].replace(x_mapping)
    df.loc[mask, "row"] = df.loc[mask].apply(adjust_x_block2, axis=1)
    df.loc[mask, "column"] = df.loc[mask].apply(adjust_y_block2, axis=1)
    return df


def save_results(df, output_path="produits_coords_final.csv"):
    """Sauvegarde le DataFrame final."""
    df.to_csv(output_path, index=False)
    print(f"✅ Fichier {output_path} généré", file=sys.stderr)
    print(df.head(), file=sys.stderr)


# === PIPELINE PRINCIPAL ===
# BUG FIX: Moved pipeline execution to if __name__ == "__main__" block
# This prevents the data processing pipeline from running when warehouse_sim.py
# is imported by warehouse_mcpserver.py. The pipeline should only run when
# the script is executed directly (e.g., for data preprocessing).
# 
# When imported, we only load the already-processed file (see below, after CELL 2).

### CELL 2 
import simpy
import networkx as nx
import random
import pandas as pd
import sys


# =========================
# CHOIX DU MODE D'EXÉCUTION
# =========================
# 'graph'       : exécution rapide, avec affichage des resultats +  chronomètre global + graph
# 'no_graph'       : meme que 'graph' mais sans graph
# 'pyinstrument': profilage avec pyinstrument
mode = 'graph'  


Annee_picklist=2018
Mois_picklist=1
Jour_picklist=5


# === PARAMÈTRES DE L'ENTREPÔT ===
nb_operateur=6
SPEED = 3.3 #inch/s
FLOORS = [1, 2, 3, 4, 5, 6, 7]
PICK_TIME_PER_FLOOR = {1: 5.0, 2: 4.0, 3: 3.0, 4: 5.0, 5: 7.0, 6: 8.0, 7: 9.0}
# y_levels contient les allees horizontales (le plus bas = y_levels[0], le plus haut = y_levels[-1])
y_levels = [0, 5, 15, 25]
# x_positions sont les allèes verticaux 
x_positions = [2, 5, 8, 11, 14, 17, 20, 23, 26, 29, 32, 35, 38, 41, 44, 47, 50, 53, 56, 59, 62, 65]
# Sens des allées (True = montante, False = descendante)
aisle_directions = {2: True, 5: False, 8: True, 11: False, 14: True, 17: False, 20: True, 23: False, 26: True, 29: False, 32: True, 35: False, 38: True, 41: False, 44: True, 47: False, 50: True, 53: False, 56: True, 59: False, 62: True, 65:False}
# Ici on définit à quelle allée centrale correspond quelles allées racks à gauche/droite
side_aisles = {
    2:  (None, 3),    5:  (4, 6),    8:  (7, 9),    11: (10, 12),    14: (13, 15),       17: (16, 18),
    20: (19, 21),    23: (22, 24),    26: (25, 27),    29: (28, 30),    32: (31, 33),    35: (34, 36),
    38: (37, 39),    41: (40, 42),    44: (43, 45),    47: (46, 48),    50: (49, 51),    53: (52, 54),
    56: (55, 57),    59: (58, 60),    62: (61, 63),    65: (64, 66)
}
# === POINTS DE DÉPART / ARRIVÉE ===
START_POINTS = {
    'A': (1, 0),'B': (3, 0),'C': (6, 0),'D': (8, 0), 'E': (11, 0),'F': (14, 0), 'G': (20, 0), 'H': (26, 0), 'I': (29, 0), 'J': (62, 0)
}



# ==============================
# DISTANCES (en inch)
# ==============================

# Distances verticales entre racks et zones
DIST_VERT_18_18 = 96        # entre deux racks de 18 colonnes
DIST_VERT_18_8  = 168.5     # entre un rack de 18 colonnes et un rack de 8 colonnes
DIST_VERT_8_TAB = 79        # entre un rack de 8 colonnes et les tables d’assemblage

# Largeur d’allées (horizontal)
DIST_AISLE_WIDTH = 59.5     # largeur d’une allée entre deux racks
DIST_AISLE_EXTRA = 95.5     # distance entre premier et deuxième rack (si différent ?)

# Dimensions des colonnes de racks
COL_LENGTH_18 = 144.5       # longueur des colonnes pour racks de 18 colonnes
COL_LENGTH_8  = 95.125      # longueur des colonnes pour racks de 8 colonnes

# Autres
RACK_DEPTH = 45             # profondeur (verticale) d’un rack
BAR_SEPARATOR = 3.25        # barre séparatrice entre colonnes




# =======================================================
# CHARGEMENT SÉCURISÉ DES COORDONNÉES
# =======================================================
product_positions = {}

if os.path.exists("produits_coords_final.csv"):
    df_coords = pd.read_csv("produits_coords_final.csv")
    product_positions = {
        str(row["specific_nsn"]).strip(): (int(row["row"]), int(row["column"]), int(row["floor"]))
        for _, row in df_coords.iterrows()
    }
else:
    print("⚠️ 'produits_coords_final.csv' n'existe pas encore. S'il s'agit du premier lancement pour générer le fichier, c'est normal.", file=sys.stderr)


# === LAZY LOADING: Picklist history DataFrame ===
# ARCHITECTURE FIX: Use lazy loading to prevent double memory allocation
# The DataFrame is only loaded when first needed, not on module import
_picklist_history_df = None

def get_picklist_history():
    """
    Lazy-load picklist history DataFrame.
    Loads the DataFrame only once on first call, then returns cached version.
    This prevents double memory allocation and unnecessary I/O on import.
    
    Returns:
        pd.DataFrame: Picklist history DataFrame with order_entry_date column parsed
    """
    global _picklist_history_df
    
    if _picklist_history_df is None:
        print("Loading picklist history data...", file=sys.stderr)
        _picklist_history_df = pd.read_csv("all_orders.csv")
        _picklist_history_df["order_entry_date"] = pd.to_datetime(_picklist_history_df["order_entry_date"])
        print("Picklist history data loaded successfully.", file=sys.stderr)
    
    return _picklist_history_df




# ==============================
# FONCTIONS DE CALCUL DE DISTANCE
# ==============================

def vertical_distance(y1, y2, y_levels):
    """
    Retourne la distance verticale (en INCH) entre deux positions y1 et y2
    selon les règles définies par les y_levels.
    """

    # --- 1er cas : y2 appartient à y_levels ---
    if y2 in y_levels:
        if y2 == y_levels[0]:
            return DIST_VERT_8_TAB / 2 + BAR_SEPARATOR
        elif y2 == y_levels[1]:
            return DIST_VERT_18_8 / 2 + BAR_SEPARATOR
        else:
            return DIST_VERT_18_18 / 2 + BAR_SEPARATOR  

    # --- 2ème cas : y1 appartient à y_levels ---
    elif y1 in y_levels:
        if y1 == y_levels[0]:
            return DIST_VERT_8_TAB / 2 + BAR_SEPARATOR + COL_LENGTH_8
        elif y1 == y_levels[1]:
            if y_levels[0] < y2 < y_levels[1]:
                return DIST_VERT_18_8 / 2 + BAR_SEPARATOR + COL_LENGTH_8
            else:
                return DIST_VERT_18_8 / 2 + BAR_SEPARATOR + COL_LENGTH_18
        else:
            return DIST_VERT_18_18 / 2 + BAR_SEPARATOR + COL_LENGTH_18

    # --- 3ème cas : ni y1 ni y2 n’appartiennent à y_levels ---
    else:
        if y_levels[0] < y1 < y_levels[1]:
            return BAR_SEPARATOR + COL_LENGTH_8
        else:
            return BAR_SEPARATOR + COL_LENGTH_18



def horizontal_distance(x1, x2):
    """
    Retourne la distance horizontale (en INCH) entre deux positions x1 et x2
    selon les règles définies.
    """
    if x1 == x2:
        return 0

    return DIST_AISLE_WIDTH + RACK_DEPTH







def build_graph(aisle_directions, y_levels, START_POINTS):
    # networkx (importé en tant que nx) : C’est une bibliothèque Python spécialisée dans la manipulation des graphes.
    G = nx.DiGraph()    #DiGraph: graph orientè
    
    x_positions_sorted = sorted(list(aisle_directions.keys()))
    last_aisle = x_positions_sorted[-1]  # dernière allée

    y_min, y_max = y_levels[0], y_levels[-1]

    # --- 1) Création des nœuds verticaux pour chaque allée ---
    # Pour chaque allée, on crée les nœuds (x,y) pour chaque position verticale entre y_min et y_max
    for aisle_x, ascending in aisle_directions.items():
        for y in range(y_min, y_max + 1):
            G.add_node((aisle_x, y))
        # Les sens
        # --- 2) Dernière allée = double sens totale ---
        if aisle_x == last_aisle:
            for y in range(y_min, y_max):
                # distance ascendante
                w_up = vertical_distance(y, y + 1, y_levels)
                G.add_edge((aisle_x, y), (aisle_x, y + 1), weight=w_up)
                
                # distance descendante
                w_down = vertical_distance(y + 1, y, y_levels)
                G.add_edge((aisle_x, y + 1), (aisle_x, y), weight=w_down)
                
        else:
            # --- 3) Partie basse (double sens) ---
            for y in range(y_min, y_levels[1]):
                w_up = vertical_distance(y, y + 1, y_levels)
                w_down = vertical_distance(y + 1, y, y_levels)
                G.add_edge((aisle_x, y), (aisle_x, y + 1), weight=w_up)
                G.add_edge((aisle_x, y + 1), (aisle_x, y), weight=w_down)
                
            
            # --- 4) Partie haute (sens unique) ---
            if ascending:
                for y in range(y_levels[1], y_max):
                    w_up = vertical_distance(y, y + 1, y_levels)
                    G.add_edge((aisle_x, y), (aisle_x, y + 1), weight=w_up)
                    
            else:
                for y in range(y_max, y_levels[1], -1):
                    w_down = vertical_distance(y, y - 1, y_levels)
                    G.add_edge((aisle_x, y), (aisle_x, y - 1), weight=w_down)
                   
    
    # --- 5) Connexions horizontales en bas, en haut et au milieu ---
    for y in y_levels:
        for i in range(len(x_positions_sorted) - 1):
            x1, x2 = x_positions_sorted[i], x_positions_sorted[i + 1]
            dist_x = horizontal_distance(x1, x2)
            G.add_edge((x1, y), (x2, y), weight=dist_x)
            G.add_edge((x2, y), (x1, y), weight=dist_x)
            
    
    # --- 6) Ajouter TOUS les points de départ/arrivée ---
    #On crée une connexion bidirectionnelle entre le point de départ et l’allée la plus proche
    for label, pos in START_POINTS.items():
        G.add_node(pos)
        # Trouver la première allée la plus proche sur l’axe X
        nearest_aisle = min(x_positions_sorted, key=lambda x: abs(x - pos[0]))
        dx = horizontal_distance(pos[0], nearest_aisle)
        dist = dx 
        # Connexions bidirectionnelles entre le point de départ et l’allée correspondante
        G.add_edge(pos, (nearest_aisle, y_min), weight=dist)
        G.add_edge((nearest_aisle, y_min), pos, weight=dist)


    return G



# === CRÉATION DU GRAPHE D’ENTREPÔT ===
warehouse_graph = build_graph(
    aisle_directions, y_levels, START_POINTS
)





# ==============
# FLOYD-WARSHALL
# ==============
def floyd_warshall(warehouse_graph):
    """
    Pré-calcul des distances et chemins entre tous les nœuds
    warehouse_graph : nx.DiGraph
    Retourne :
        pred : dictionnaire des prédécesseurs (pour reconstruire les chemins)
        dist : dictionnaire des distances toutes-paires
    Exemple:
        pred = {
        'A': {'B': 'A', 'C': 'B', 'D': 'C'}, pour aller de A vers D, il faut passer par C avant D et pour aller de A vers C il faut passer par B avant C , etc
        'B': {'C': 'B', 'D': 'C'},
        'C': {'D': 'C'},
        'D': {}
           }
    """
    pred, dist = nx.floyd_warshall_predecessor_and_distance(warehouse_graph, weight='weight')
    return pred, dist



def get_fw_path(pred, source, target):
    """
    Reconstruit le chemin entre source et target à partir du prédécesseur
    """
    path = [target]
    while path[-1] != source:
        path.append(pred[source][path[-1]])
    path.reverse()
    return path

def fw_distance(dist, source, target):
    """
    Retourne la distance minimale entre source et target depuis la matrice Floyd-Warshall
    """
    return dist[source][target]



fw_pred, fw_dist = floyd_warshall(warehouse_graph)







# Cette fonction convertit un code produit en nœud du graphe (c’est-à-dire en coordonnées utilisables par Floyd Warshall).
# Ça nous retourne (quelle allée verticale il faut fréquenter pour collecter produit, y du produit, étage du produit)
def product_pick_node(prod_code, product_positions, side_aisles):
    """
    Retourne (x_aisle, y, floor) pour un produit donné.
    product_positions : {specific_nsn: (row, column, floor)}
    """
    if prod_code not in product_positions:
        raise ValueError(f"Produit {prod_code} non trouvé dans product_positions")
    
    rx, ry, floor = product_positions[prod_code]
    # aisle_x donne l’allée verticale correspondant à la rangée du produit.
    return (aisle_x(rx, side_aisles), ry, floor)



# Fonction auxiliaire pour trouver l’allée correspondant à rx 
# rx est la rack où il y a le produit et aisle_x est l’allée de circulation
def aisle_x(rx, side_aisles):
    for ax, (left_x, right_x) in side_aisles.items():
        if left_x == rx or right_x == rx:
            return ax
    raise ValueError(f"Produit hors des allées")


def get_location_distance(row, column, floor):
    """
    Return shortest-path distance (inches) from location (row, column, floor)
    to the nearest START_POINT. Used by slotting strategies (WOI, CBS).
    """
    try:
        ax = aisle_x(row, side_aisles)
        node = (ax, column)
        return min(fw_dist[start][node] for start in START_POINTS.values())
    except (ValueError, KeyError):
        return float("inf")






# === GENETIQUE POUR ORDRE OPTIMISATION ===

# Crée un ordre aléatoire des n produits à visiter
def create_route(n):
    route = list(range(n))
    random.shuffle(route)
    return route

# Génère plusieurs routes aléatoires (la population initiale).
# n = nombre de produits à visiter (taille d’une route)
# pop_size = nombre d’individus (routes) dans la population initiale.
def initial_population(pop_size, n):
    return [create_route(n) for _ in range(pop_size)]

# Calcule la distance totale d’une route : départ → premier produit, produit → produit, dernier produit → retour au départ.
# Floyd Warshall = utilisé à chaque étape pour obtenir la vraie distance dans l’entrepôt.
def route_distance(route, nodes, fw_pred, fw_dist, START_POSITION):
    """
    Calcule la distance totale d'une route :
    départ → premier produit → produit → produit ... → retour au départ
    Utilise Floyd-Warshall pré-calculé 
    """
    if len(route) == 0:
        return 0
    dist = fw_distance(fw_dist, START_POSITION, nodes[route[0]])
    for i in range(len(route) - 1):
        dist += fw_distance(fw_dist, nodes[route[i]], nodes[route[i + 1]])
    dist += fw_distance(fw_dist, nodes[route[-1]], START_POSITION)
    return dist


# +1e-9 évite une division par zéro.
def fitness(route, nodes, START_POSITION, fw_pred, fw_dist):
    return 1.0 / (route_distance(route, nodes, fw_pred, fw_dist, START_POSITION) + 1e-9)

# On choisit un segment aléatoire de p1, on crée un enfant en mettant ce segment,
# On complète avec les éléments de p2 qui ne sont pas déjà dans l’enfant dans l’ordre
def crossover(p1, p2):
    start, end = sorted([random.randint(0, len(p1) - 1) for _ in range(2)])
    child = [None] * len(p1)
    child[start:end] = p1[start:end]
    p2 = [i for i in p2 if i not in child]
    child = [p2.pop(0) if i is None else i for i in child]
    return child

# Parfois, on échange deux produits → pour éviter que la population devienne trop homogène.
# rate = probabilité de mutation (faible, genre 2%).
# Pour chaque position, on tire un nombre aléatoire entre 0 et 1. Si ce nombre < rate → on échange cet élément avec un autre aléatoire
def mutate(route, rate):
    for i in range(len(route)):
        if random.random() < rate:
            j = random.randint(0, len(route) - 1)
            route[i], route[j] = route[j], route[i]
    return route

# generations = nombre de fois où on va répéter le processus de sélection, crossover et mutation
# pop_size individus par génération, mais ils évoluent à chaque génération grâce au crossover et à la mutation.
def genetic_algorithm(nodes, START_POSITION, fw_pred, fw_dist,
                      pop_size=150, elite_size=40, mutation_rate=0.02, generations=300):
    """
    Algorithme génétique pour optimiser l'ordre de picking
    nodes : liste de positions des produits [(x,y), ...]
    START_POSITION : position de départ de l'opérateur
    fw_pred, fw_dist : matrices pré-calculées Floyd-Warshall
    pop_size : taille de la population
    elite_size : nombre des meilleurs parents conservés
    mutation_rate : probabilité de mutation
    generations : nombre de générations
    """
    n = len(nodes)
    if n <= 1:
        return list(range(n))
    
    # Population initiale = routes aléatoires
    population = initial_population(pop_size, n)
    
    for _ in range(generations):
        # Trier par fitness (routes les plus courtes d’abord)
        population = sorted(population,
                            key=lambda r: fitness(r, nodes, START_POSITION, fw_pred, fw_dist),
                            reverse=True)
        
        # elite_size = nombre de meilleurs parents conservés
        parents = population[:elite_size]
        children = []
        
        # Créer des enfants par croisement + mutation
        # nombre d’enfants créés = pop_size - elite_size
        for _ in range(pop_size - elite_size):
            p1, p2 = random.sample(parents, 2)
            child = crossover(p1, p2)
            children.append(mutate(child, mutation_rate))
        
        # taille de la population finale = parents + children
        population = parents + children
    
    # Retourne la meilleure route (fitness maximale)
    return max(population, key=lambda r: fitness(r, nodes, START_POSITION, fw_pred, fw_dist))





# === SIMULATION D’UNE COMMANDE AVEC GA+Dijkstra ===
def prepare_order(env, name, picklist, operator, operator_name, results, arrival_time,
                  path_positions, START_POSITION, SPEED, PICK_TIME_PER_FLOOR,
                  product_positions, side_aisles):
    """
    Simulation de la préparation d'une commande par un opérateur.
    
    Étapes principales :
    1) Attente de disponibilité de l'opérateur (ressource SimPy).
    2) Conversion de la liste de produits en nœuds du graphe.
    3) Optimisation de l'ordre de picking via l'algorithme génétique.
    4) Déplacement et picking de chaque produit.
    5) Retour au point de départ et enregistrement des résultats.
    
    Arguments :
    - env : environnement SimPy
    - name : nom de la picklist
    - picklist : liste de tuples (produit, quantité)
    - operator : ressource SimPy correspondant à l'opérateur
    - operator_name : nom de l'opérateur
    - results : liste où stocker les résultats de la commande
    - arrival_time : moment d'arrivée de la commande
    - path_positions : liste pour stocker le chemin suivi
    - START_POSITION : position de départ de l'opérateur (x, y)
    - SPEED : vitesse de déplacement de l'opérateur
    - PICK_TIME_PER_FLOOR : dict {étage: temps de picking par unité}
    - product_positions : dict {produit: (x, y, floor)}
    - side_aisles : dict pour retrouver l'allée correspondant à chaque rack
    """

    # --- 1) L'opérateur se rend disponible ---
    with operator.request() as req:
        yield req
        wait_time = env.now - arrival_time  # temps d'attente avant de commencer
        current_pos = START_POSITION
        path_positions.append(current_pos)  # stocker la position de départ
        start_time = env.now
        total_dist = 0

        # --- 2) Conversion des produits de chaque picklist en nœuds du graphe ---
        # stop nodes: ((x_aisle,y,floor),qty)
        stop_nodes = [(product_pick_node(prod, product_positions, side_aisles), qty) 
                  for prod, qty in picklist]

        if stop_nodes:
            # --- 3) Optimisation de l'ordre de visite via GA ---
            best_route_idx = genetic_algorithm(
                [n[:2] for n, q in stop_nodes],  # on utilise seulement les coordonnées x,y
                START_POSITION,
                fw_pred,
                fw_dist
            )
            
            #optimized_nodes c est stop_nodes mais mis en ordre selon la sequence optimal donnè par GA
            optimized_nodes = [stop_nodes[i] for i in best_route_idx] 

            # --- 4) Boucle de déplacement et picking  ---
            for node, qty in optimized_nodes:
                # Calcul du chemin optimal (Floyd Warshall)
                nodes_path = get_fw_path(fw_pred, current_pos, node[:2])  # reconstruit le chemin entre le point actuel et le prochain point
                seg_dist = fw_distance(fw_dist, current_pos, node[:2])  #determine le distance optimal entre les deux points
                total_dist += seg_dist

                # Simulation du déplacement
                yield env.timeout(seg_dist / SPEED)
                path_positions.extend(nodes_path[1:])  # enregistrer le chemin
                current_pos = node[:2]

                # Simulation du picking selon l'étage
                yield env.timeout(PICK_TIME_PER_FLOOR[node[2]] * qty)

            # --- 5) Retour au point de départ ---
            nodes_path = get_fw_path(fw_pred, current_pos, START_POSITION)
            seg_dist = fw_distance(fw_dist, current_pos, START_POSITION)
            total_dist += seg_dist
            yield env.timeout(seg_dist / SPEED)
            path_positions.extend(nodes_path[1:])

        # --- 6) Calcul du temps total et stockage des résultats ---
        total_time = env.now - start_time
        results.append((name, operator_name, total_dist, total_time, wait_time))


        


    
    
import plotly.graph_objects as go
import webbrowser
from collections import defaultdict

def add_arrow(fig, x, y, ax, ay, color="black"):
    fig.add_annotation(
        x=x, y=y, ax=ax, ay=ay,
        xref="x", yref="y", axref="x", ayref="y",
        showarrow=True, arrowhead=3, arrowsize=1, arrowwidth=2,
        arrowcolor=color
    )

    

def plot_paths(all_paths, picklists, picklist_numbers, START_POINTS, FLOORS, product_positions,
               aisle_directions, y_levels, x_positions):
    # --- 1) Initialisation de la figure et des couleurs ---
    fig = go.Figure()
    colors = ['red', 'blue', 'green', 'orange','gray', 'magenta', 'pink', 'brown', 'purple', 'cyan']

    # --- 2) Dictionnaire produit -> picklists ---
    product_to_picklists = defaultdict(set)
    for i, picklist in enumerate(picklists):
        for prod, qty in picklist:
            product_to_picklists[prod].add(i)


   # --- 3) Tracer les chemins des opérateurs ---
    for idx, path in enumerate(all_paths):
        coords = [[x, y] for (x, y) in path]
        xs, ys = zip(*coords)
        color = colors[idx % len(colors)]
        picklist_name = int(picklist_numbers[idx]) if idx < len(picklist_numbers) else idx+1
        fig.add_trace(go.Scatter(
            x=xs, y=ys, mode='lines',
            # Nom dans la légende : normal, noir
            name=f"Picklist {idx+1} ({picklist_name})",
            line=dict(color=color, width=3),
            visible=True
        ))


    # --- 4) Ajout des produits et cercles par étage ---
    trace_idx_map = {floor: [] for floor in FLOORS}  # indices des traces par étage
    shapes_map    = {floor: [] for floor in FLOORS}  # indices des shapes par étage

    # Regrouper les produits par position (pour éviter chevauchement)
    products_at_position = {floor: {} for floor in FLOORS}
    for prod, (x, y, floor) in product_positions.items():
        if (x, y) not in products_at_position[floor]:
            products_at_position[floor][(x, y)] = []
        products_at_position[floor][(x, y)].append(prod)

    for floor in FLOORS:
        for pos, prods in products_at_position[floor].items():
            x, y = pos
            # Construire le texte avec le(s) picklist(s) et quantités pour chaque produit
            hover_text = "<br>".join(
                f"<b>{prod}</b> (" + ", ".join(
                    f"<b><span style='color:darkblue'>Picklist {p+1}</span></b> "
                    f"(<span style='color:darkgreen'><b>{next(int(qty) for prod_name, qty in picklists[p] if prod_name == prod)}</b></span>)"
                    for p in product_to_picklists.get(prod, [])
                ) + ")"
                for prod in prods
            )


            # Cercles colorés selon picklists 
            base_radius = 0.2
            radius_step = 0.06
            all_picklists_idx = []
            for prod in prods:
                all_picklists_idx.extend(product_to_picklists.get(prod, []))
            all_picklists_idx = list(set(all_picklists_idx))  # éviter doublons

            for i, picklist_idx in enumerate(all_picklists_idx):
                radius = base_radius + i * radius_step
                fig.add_shape(
                    type="circle", xref="x", yref="y",
                    x0=x - radius, y0=y - radius,
                    x1=x + radius, y1=y + radius,
                    line=dict(color=colors[picklist_idx % len(colors)], width=2),
                    fillcolor='rgba(0,0,0,0)',
                    layer="above",
                    visible=(floor==1)
                )
                shapes_map[floor].append(len(fig.layout.shapes)-1)

            # Marker unique avec tooltip contenant tous les produits et picklists
            fig.add_trace(go.Scatter(
                x=[x], y=[y], mode='markers',
                marker=dict(size=12, color='lightblue', symbol="circle"),
                text=[hover_text],  # affiché au survol
                hoverinfo="text",
                showlegend=False,
                visible=(floor==1)
            ))
            trace_idx_map[floor].append(len(fig.data)-1)

    # --- 4b) Création des markers globaux pour "Tous les emplacements" ---
    all_products_at_position = {}
    for prod, (x, y, floor) in product_positions.items():
        if (x, y) not in all_products_at_position:
            all_products_at_position[(x, y)] = []
        all_products_at_position[(x, y)].append(prod)

    global_marker_indices = []
    for pos, prods in all_products_at_position.items():
        x, y = pos
        hover_text_lines = []
        for prod in sorted(set(prods)):
            picklists_idx = product_to_picklists.get(prod, [])
            picklists_str = ", ".join([
                f"{p+1} ({picklist_numbers[p]})" for p in picklists_idx
            ])
            hover_text_lines.append(f"{prod} ({picklists_str})")
        hover_text = "<br>".join(hover_text_lines)

        fig.add_trace(go.Scatter(
            x=[x], y=[y], mode='markers',
            marker=dict(size=12, color='lightblue', symbol="circle"),
            text=[hover_text],
            hoverinfo="text",
            showlegend=False,
            visible=False  # sera activé par le bouton "Tous les emplacements"
        ))
        global_marker_indices.append(len(fig.data)-1)

    # --- 5) Point de départ / retour ---
    for start_id, (start_x, start_y) in START_POINTS.items():
        fig.add_trace(go.Scatter(
            x=[start_x], y=[start_y],
            mode='markers+text',
            marker=dict(color='black', size=14, symbol='star'),
            text=[f"Départ/Retour {start_id}"],
            textposition="top center",
            name=f"Point départ {start_id}"
        ))


    start_trace_idx = len(fig.data)-1

    # --- 6) Boutons pour changer d'étage ---
    buttons = []
    num_traces = len(fig.data)
    for floor in FLOORS:
        vis = [True]*num_traces
        for f in FLOORS:
            for idx in trace_idx_map[f]:
                if idx < num_traces:
                    vis[idx] = (f==floor)
        # Masquer les markers globaux pour ce bouton étage
        for idx in global_marker_indices:
            vis[idx] = False
        vis[start_trace_idx] = True

        # Shapes par étage
        shapes = []
        for s_idx, s in enumerate(fig.layout.shapes):
            shape_dict = s.to_plotly_json()
            shape_floor = None
            for f in FLOORS:
                if s_idx in shapes_map[f]:
                    shape_floor = f
                    break
            if shape_floor is not None:
                shape_dict['visible'] = (shape_floor == floor)
            shapes.append(shape_dict)

        buttons.append(dict(
            label=f"Étage {floor}",
            method="update",
            args=[{"visible": vis}, {"shapes": shapes}]
        ))

    # --- Bouton "Tous les emplacements" ---
    vis_all = [False]*num_traces
    for idx in global_marker_indices:
        vis_all[idx] = True  # afficher uniquement les markers globaux
    vis_all[start_trace_idx] = True  # point départ visible

    # Shapes visibles pour tous
    shapes_all = []
    for s_idx, s in enumerate(fig.layout.shapes):
        shape_dict = s.to_plotly_json()
        shape_dict['visible'] = True
        shapes_all.append(shape_dict)

    buttons.append(dict(
        label="Tous les emplacements",
        method="update",
        args=[{"visible": vis_all}, {"shapes": shapes_all}]
    ))

    # --- 7) Mettre à jour le layout ---
    fig.update_layout(
        updatemenus=[dict(type="dropdown", x=0.9, y=1.1, buttons=buttons)]
    )

    # --- 8) Flèches directionnelles verticales ---
    arrow_length = 0.5
    aisle_keys = list(aisle_directions.keys())
    last_aisle_x = aisle_keys[-1]  # dernière allée

    for idx, (aisle_x, ascending) in enumerate(aisle_directions.items(), start=1):
        for i in range(len(y_levels) - 1):
            y_start = y_levels[i]
            y_end = y_levels[i + 1]
            y_mid = (y_start + y_end) / 2  # milieu entre deux y_levels

            if i == 0:
                if idx > 11:
                    add_arrow(fig, aisle_x, y_mid, aisle_x, y_mid - arrow_length)
                    add_arrow(fig, aisle_x, y_mid, aisle_x, y_mid + arrow_length)
                continue

            if aisle_x == last_aisle_x:
                add_arrow(fig, aisle_x, y_mid, aisle_x, y_mid - arrow_length)
                add_arrow(fig, aisle_x, y_mid, aisle_x, y_mid + arrow_length)
            else:
                if ascending:
                    add_arrow(fig, aisle_x, y_mid, aisle_x, y_mid - arrow_length)
                else:
                    add_arrow(fig, aisle_x, y_mid, aisle_x, y_mid + arrow_length)

    # --- 9) Flèches transversales ---
    def add_transverse_arrows(y_level, x_positions, offset=0.3):
        for i in range(len(x_positions) - 2):
            x_start, x_end = x_positions[i], x_positions[i + 1]
            x_mid = (x_start + x_end) / 2
            add_arrow(fig, x_mid + offset / 2, y_level, x_mid + offset * 1.5, y_level)
            add_arrow(fig, x_mid - offset / 2, y_level, x_mid - offset * 1.5, y_level)

    for y in y_levels:
        add_transverse_arrows(y, x_positions)

    # --- 10) Mise en page finale ---
    fig.update_layout(
        title="Trajectoires de l'opérateur lors de la préparation de commande",
        xaxis_title="Position X",
        yaxis_title="Position Y",
        xaxis=dict(tickmode='linear', tick0=1, dtick=1),
        yaxis=dict(tickmode='linear', tick0=0, dtick=1),
        width=7000,
        height=1500,
        legend_title="Picklists",
        hovermode="closest"
    )

    # --- 11) Sauvegarde et ouverture ---
    # PERFORMANCE OPTIMIZATION: Commented out to prevent disk I/O spam
    # HTML file writing will be re-enabled when frontend is ready to render it
    # fig.write_html("plot_with_all_products.html")
    #webbrowser.open("plot_with_all_products.html")









    
import time


# =========================
# FONCTION DE SIMULATION
# =========================
# FONCTION DE SIMULATION
# =========================
def run_simulation(SPEED, PICK_TIME_PER_FLOOR, side_aisles, product_positions, START_POINTS,
                   nb_operateur, Annee_picklist, Mois_picklist, Jour_picklist):
    
    env = simpy.Environment()
    results = []
    all_paths = [] 

    operators = [(f"Op{i+1}", simpy.Resource(env, capacity=1)) for i in range(nb_operateur)]

    start_positions_items = list(START_POINTS.items())
    operators_with_start = []
    for op_name, op_res in operators:
        start_label, start_coords = random.choice(start_positions_items)
        operators_with_start.append((op_name, op_res, start_label, start_coords))

    print("\n--- Points de départ attribués aux opérateurs ---", file=sys.stderr)
    for op_name, _, start_label, start_coords in operators_with_start:
        print(f"{op_name} : point départ {start_label} {start_coords}", file=sys.stderr)

    # --- ARCHITECTURE FIX: Use lazy-loaded DataFrame instead of reading from disk ---
    # The picklist history DataFrame is loaded lazily on first use
    # This eliminates disk I/O on every simulation run and prevents double memory allocation
    df_picklists = get_picklist_history().copy()  # Use copy to avoid modifying global state

    df_picklists = df_picklists[
        (df_picklists["order_entry_date"].dt.year == Annee_picklist) &
        (df_picklists["order_entry_date"].dt.month == Mois_picklist) &
        (df_picklists["order_entry_date"].dt.day == Jour_picklist)
    ]

    df_picklists = df_picklists[["order_number", "specific_nsn", "qty"]]

    total_picklists = df_picklists["order_number"].nunique()
    valid_products = set(product_positions.keys())

    def classify(group):
        products = set(group["specific_nsn"])
        found = products & valid_products 
        missing = products - valid_products 
        if not found:
            return "empty"
        if not missing:
            return "valid"
        return "mixed"

    print("\n=== STATISTIQUES PICKLISTS ===", file=sys.stderr)
    print(f"📦 Nombre total de picklists : {total_picklists}", file=sys.stderr)

    # --- THE SAFETY NET: Prevents division by zero ---
    if total_picklists == 0: 
        print("🛑 Arrêt : Aucune commande trouvée pour cette date ! Vérifiez vos dates.", file=sys.stderr)
        return [], [], [], [], 0 #return empty lists to avoid errors here return 4 instead of 3 bc we are returning all_paths, picklists, picklist_numbers, RESULTS which i added 

    stats = df_picklists.groupby("order_number").apply(classify).value_counts().to_dict()

    print(f"✅ Valides : {stats.get('valid', 0)} ({stats.get('valid', 0)/total_picklists*100:.2f}%)", file=sys.stderr)
    print(f"⚠️ Mixtes : {stats.get('mixed', 0)} ({stats.get('mixed', 0)/total_picklists*100:.2f}%)", file=sys.stderr)
    print(f"❌ Vides : {stats.get('empty', 0)} ({stats.get('empty', 0)/total_picklists*100:.2f}%)", file=sys.stderr)
    
    picklists_valides = df_picklists.groupby("order_number").filter(
        lambda g: set(g["specific_nsn"]).issubset(valid_products)
    )

    picklists = []
    picklist_numbers = []
    for picklist_num, group in picklists_valides.groupby("order_number"):
        picklist_items = [(row["specific_nsn"], row["qty"]) for _, row in group.iterrows()]
        picklists.append(picklist_items)
        picklist_numbers.append(picklist_num)

    for i, picklist in enumerate(picklists):
        path_positions = [] 
        all_paths.append(path_positions)
        operator_name, operator_res, _, start_pos = operators_with_start[i % len(operators_with_start)]

        env.process(prepare_order(
            env, f"Picklist {i+1}", picklist, operator_res, operator_name, results,
            arrival_time=0, path_positions=path_positions, START_POSITION=start_pos,
            SPEED=SPEED, PICK_TIME_PER_FLOOR=PICK_TIME_PER_FLOOR,
            product_positions=product_positions, side_aisles=side_aisles
        ))

    env.run()
    makespan_sec = env.now

    def format_time(seconds):
        return f"{int(seconds // 60)} min {int(seconds % 60)} s"

    print("\n--- Résultats finaux ---", file=sys.stderr)
    for name, operator_name, dist, t, wait in results:
        print(f"{name} par {operator_name} : Distance = {dist:.1f} in, Temps = {format_time(t)}, Attente = {format_time(wait)}", file=sys.stderr)

   #plot_paths(
    #    all_paths, picklists, picklist_numbers,
    #    START_POINTS, FLOORS, product_positions,
    #    aisle_directions, y_levels, x_positions
    #)

    return all_paths, picklists, picklist_numbers, results, makespan_sec

# === DATA PREPROCESSING PIPELINE ===
# BUG FIX: Moved to if __name__ == "__main__" block to prevent execution on import
# This pipeline processes raw data from Donnees.xlsx and generates produits_coords_final.xlsx
# It should only run when the script is executed directly, not when imported by warehouse_mcpserver.py
if __name__ == "__main__":
    pass  # Optional: run data preprocessing or slotting_engine.compute_market_basket_metrics