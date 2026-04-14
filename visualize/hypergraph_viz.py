#!/usr/bin/env python3
"""
Hypergraph visualization for mental health chatbot papers.
Outputs static PNG by default. Interactive HTML (pyvis) is opt-in.
"""
import sys
import argparse
from pathlib import Path
from collections import Counter
import networkx as nx

PROJECT_ROOT = Path(__file__).resolve().parent.parent

ENTITY_COLORS = {
    # Tech & System Design
    "SYSTEM":               "#F5A623",   # orange
    "MODEL_TYPE":           "#4C9BE8",   # blue
    "TRAINING_ADAPTATION":  "#1E6FBF",   # dark blue
    "INTERACTION_DESIGN":   "#20B2AA",   # teal
    "DEPLOYMENT_SETTING":   "#87CEEB",   # sky blue
    # Clinical & Psychological
    "TARGET_CONDITION":     "#E8694C",   # red-orange
    "THERAPEUTIC_FRAMEWORK":"#7B5EA7",   # purple
    "OUTCOME_MEASURE":      "#4CAF82",   # green
    "INTERVENTION_FRAMEWORK":"#9C27B0",  # violet
    # Methodology & Evaluation
    "STUDY_DESIGN":         "#50BFD5",   # cyan
    "EVALUATION_DIMENSION": "#8BC34A",   # lime
    # Safety & Governance
    "RISK_STRATIFICATION":  "#DC143C",   # crimson
    "SAFETY_FRAMEWORK":     "#E84C8B",   # pink
    "GOVERNANCE_STANDARD":  "#DAA520",   # dark gold
    # Cross-cutting
    "USE_CASE_TAG":         "#00CED1",   # dark turquoise
    "CONCEPT":              "#9E9E9E",   # grey (fallback)
}
HYPEREDGE_COLOR = "#FFD700"  # gold


def load_graph(graphml_path: Path) -> nx.Graph:
    G = nx.read_graphml(str(graphml_path))
    print(f"Loaded: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")
    return G


def classify_nodes(G: nx.Graph):
    hyperedges, entities = [], []
    for n, d in G.nodes(data=True):
        if d.get("role") == "hyperedge":
            hyperedges.append(n)
        else:
            entities.append(n)
    return hyperedges, entities


def make_pyvis_html(G: nx.Graph, out_path: Path, title: str = "HyperGraph",
                    min_hyperedge_degree: int = 2):
    """Interactive HTML with pyvis. Filter to hyperedges connected to ≥N entities."""
    from pyvis.network import Network

    net = Network(height="800px", width="100%", bgcolor="#1a1a2e",
                  font_color="white", notebook=False)
    net.barnes_hut(gravity=-3000, central_gravity=0.3, spring_length=120)

    hyperedges, entities = classify_nodes(G)

    # Only keep hyperedges with enough connections (more interesting for report)
    kept_hyperedges = {h for h in hyperedges
                       if G.degree(h) >= min_hyperedge_degree}

    # Entity nodes touched by kept hyperedges
    kept_entities = set()
    for h in kept_hyperedges:
        kept_entities.update(G.neighbors(h))

    # Add entity nodes
    for e in kept_entities:
        d = G.nodes[e]
        raw_type = d.get("entity_type", "CONCEPT").strip().strip('"').upper()
        etype = raw_type if raw_type in ENTITY_COLORS else "CONCEPT"
        label = e.strip('"').strip("<>").replace("hyperedge", "").strip()[:40]
        net.add_node(e, label=label, color=ENTITY_COLORS[etype],
                     title=f"[{etype}] {d.get('description', '')[:200]}",
                     shape="dot", size=15)

    # Add hyperedge nodes (diamond shape)
    for h in kept_hyperedges:
        d = G.nodes[h]
        label = h.strip('"').replace("<hyperedge>", "").strip()[:50] + "…"
        net.add_node(h, label=label, color=HYPEREDGE_COLOR,
                     title=f"Hyperedge (degree={G.degree(h)}): {h[:300]}",
                     shape="diamond", size=20)

    # Add edges
    for h in kept_hyperedges:
        for nbr in G.neighbors(h):
            if nbr in kept_entities:
                net.add_edge(h, nbr, color="#ffffff33", width=1)

    net.set_options("""
    {
      "nodes": {"font": {"size": 11}},
      "edges": {"smooth": {"type": "continuous"}},
      "interaction": {"hover": true, "tooltipDelay": 100},
      "physics": {"stabilization": {"iterations": 200}}
    }
    """)
    net.write_html(str(out_path))
    print(f"Interactive HTML → {out_path}")
    print(f"  Shown: {len(kept_hyperedges)} hyperedges, {len(kept_entities)} entities")


def make_static_png(G: nx.Graph, out_path: Path,
                    top_n_hyperedges: int = 30):
    """Static matplotlib PNG — top-N hyperedges by degree for report figure."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patches as mpatches

    hyperedges, entities = classify_nodes(G)

    # Pick top-N hyperedges by degree
    top = sorted(hyperedges, key=lambda h: G.degree(h), reverse=True)[:top_n_hyperedges]
    sub_nodes = set(top)
    for h in top:
        sub_nodes.update(G.neighbors(h))

    sub = G.subgraph(sub_nodes)
    pos = nx.spring_layout(sub, k=2.5, seed=42)

    fig, ax = plt.subplots(figsize=(16, 12))
    ax.set_facecolor("#0d1117")
    fig.patch.set_facecolor("#0d1117")

    # Draw entity nodes
    entity_nodes = [n for n in sub.nodes() if n not in top]
    for n in entity_nodes:
        d = sub.nodes[n]
        raw_type = d.get("entity_type", "CONCEPT").strip().strip('"').upper()
        etype = raw_type if raw_type in ENTITY_COLORS else "CONCEPT"
        nx.draw_networkx_nodes(sub, pos, nodelist=[n], node_color=ENTITY_COLORS[etype],
                               node_size=120, ax=ax, alpha=0.85)

    # Draw hyperedge nodes (larger, gold)
    nx.draw_networkx_nodes(sub, pos, nodelist=top, node_color=HYPEREDGE_COLOR,
                           node_size=400, node_shape="D", ax=ax, alpha=0.9)

    # Edges
    nx.draw_networkx_edges(sub, pos, alpha=0.25, edge_color="white",
                           width=0.8, ax=ax)

    # Labels for top hyperedges only.
    # Keep them centered on the diamond while preserving a dark translucent
    # background so the gold text remains readable.
    he_labels = {h: h.replace("<hyperedge>", "").strip('"')[:35] for h in top}
    nx.draw_networkx_labels(
        sub,
        pos,
        labels=he_labels,
        font_size=6,
        font_color="gold",
        font_weight="bold",
        bbox={
            "facecolor": "#0d1117",
            "edgecolor": "none",
            "alpha": 0.75,
            "pad": 0.2,
        },
        ax=ax,
    )

    # Legend
    patches = [mpatches.Patch(color=c, label=t)
               for t, c in ENTITY_COLORS.items() if t != "CONCEPT"]
    patches.append(mpatches.Patch(color=HYPEREDGE_COLOR, label="HYPEREDGE"))
    ax.legend(handles=patches, loc="lower left", fontsize=8,
              facecolor="#1a1a2e", labelcolor="white")

    ax.set_title(f"HyperGraph — Top {top_n_hyperedges} Hyperedges",
                 color="white", fontsize=14, pad=12)
    ax.axis("off")
    plt.tight_layout()
    plt.savefig(str(out_path), dpi=150, bbox_inches="tight",
                facecolor="#0d1117")
    plt.close()
    print(f"Static PNG → {out_path}")


def print_stats(G: nx.Graph):
    """Print a quick stats summary."""
    hyperedges, entities = classify_nodes(G)
    type_counts = Counter(
        G.nodes[e].get("entity_type", "?").strip().strip('"').upper()
        for e in entities
    )
    degrees = sorted([G.degree(h) for h in hyperedges], reverse=True)

    print("\n=== HyperGraph Stats ===")
    print(f"Hyperedges : {len(hyperedges)}")
    print(f"Entities   : {len(entities)}")
    print(f"Edges      : {G.number_of_edges()}")
    print(f"\nEntity types:")
    for t, c in type_counts.most_common(10):
        print(f"  {t:<20} {c}")
    print(f"\nHyperedge degree (how many entities each connects):")
    print(f"  max={degrees[0]}  median={degrees[len(degrees)//2]}  "
          f"≥3-ary: {sum(1 for d in degrees if d >= 3)}")
    print(f"\nTop 5 hyperedges:")
    for h in sorted(hyperedges, key=lambda x: G.degree(x), reverse=True)[:5]:
        nbrs = list(G.neighbors(h))
        print(f"  [{G.degree(h)}-ary] {h[:80]}")
        for n in nbrs[:3]:
            print(f"    → {n[:60]}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--graphml", type=Path,
                        default=PROJECT_ROOT / "output/hypergraphrag_qwen3_2papers/graph_chunk_entity_relation.graphml")
    parser.add_argument("--out-dir", type=Path,
                        default=PROJECT_ROOT / "visualize/output")
    parser.add_argument("--html", action="store_true",
                        help="Also export the interactive pyvis HTML")
    parser.add_argument("--min-degree", type=int, default=2,
                        help="Min hyperedge degree for HTML viz")
    parser.add_argument("--top-n", type=int, default=30,
                        help="Top-N hyperedges for PNG")
    parser.add_argument("--stats-only", action="store_true")
    args = parser.parse_args()

    G = load_graph(args.graphml)
    print_stats(G)

    if args.stats_only:
        return

    args.out_dir.mkdir(parents=True, exist_ok=True)
    make_static_png(G, args.out_dir / "hypergraph_report.png",
                    top_n_hyperedges=args.top_n)
    if args.html:
        make_pyvis_html(G, args.out_dir / "hypergraph_interactive.html",
                        min_hyperedge_degree=args.min_degree)
    else:
        print("Skipping pyvis HTML output (use --html to enable it).")


if __name__ == "__main__":
    main()
