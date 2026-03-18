# Integrating LLMs with Simulation Systems: A Methodological Framework

> Bachelor Thesis in Computer Science — Myriam Dardour, École Polytechnique (2025/2026)  
> Advisors: Bruno Agard (Polytechnique Montréal) · Ambre Dupuis (Université du Québec à Trois-Rivières)  
> Industrial partner: Logistik Unicorp  
---

## Research Summary

This project proposes and validates a **methodological framework for integrating LLMs with simulation systems** to make simulation-based decision support accessible to non-expert users. The core design principle is a strict **separation between reasoning and computation**: the LLM interprets user intent, orchestrates tool calls, and explains results while all numerical outputs originate exclusively from the simulation environment, never from the model itself.

The methodology is implemented and validated as a proof of concept in **warehouse slotting analysis**, developed in collaboration with Logistik Unicorp, a Canadian uniform distribution company. Users interact with a warehouse picking simulation through natural language to evaluate slotting strategies and staffing configurations.

The framework is built on three pillars: a **decoupled architecture**, a **tool layer based on the Model Context Protocol (MCP)**, and an **agentic workflow** with a controlled iterative reasoning loop.

---

## Architecture

```
Browser (index.html)
    │  HTTP POST /chat
    ▼
FastAPI Backend (app.py)          ← API layer: routes requests, manages session
    │
    ▼
MCP Client (warehouse_mcpclient.py)
    │  OpenAI API  ──►  LLM (gpt-oss-120b via Groq, temperature=0.2)
    │  MCP stdio protocol           
    ▼                               
MCP Server (warehouse_mcpserver.py)   ← tool layer: exposes run_sim()
    │
    ▼
Slotting Engine (slotting_engine.py)  ← computes product→slot assignments
    │
    ▼
Simulation Engine (warehouse_sim.py)  ← SimPy DES + Floyd-Warshall + genetic algorithm
    │
    ▼
CSV Data
```

**Agentic loop:** user message → completion request (system prompt + history + tool definitions) → LLM returns tool use response → MCP client dispatches parallel tool calls → simulation runs → tool results appended to history → next completion request → LLM returns final text response → user.

---

## Components

### `app.py` — FastAPI Backend (API Layer)
Serves the web UI and exposes:
- `GET /` — serves `index.html`
- `POST /chat` — forwards message to MCP client, returns LLM response
- `POST /clear` — resets conversation history 

Manages MCP client lifecycle via FastAPI's `lifespan` context manager. If the MCP server connection cannot be established at startup, the application never reaches a state where it accepts /chat requests without a working MCP connection, FastAPI refuses to start entirely.

### `warehouse_mcpclient.py` — MCP Client
Implements the agentic workflow described in the thesis (Section 4.3.3):
- Issues completion requests combining system prompt + conversation history + tool definitions
- On tool use response: dispatches all tool calls via `asyncio.gather`
- Appends tool results paired with their tool uses to the history
- Repeats up to 5 iterations; returns last available response if limit is reached

**Context management** (thesis Section 4.6): the system prompt is a class constant injected into every completion request. it is never stored in the rolling message history so it cannot be displaced as the conversation grows. The rolling window algorithm preserves tool use / tool result pairs within the same context segment.

**Architecture note:** all completion requests are issued exclusively by the MCP client. The MCP server is restricted to tool execution only (no MCP sampling), preserving the strict separation between reasoning and computation described in thesis Section 4.7.

### `warehouse_mcpserver.py` — MCP Server (Tool Layer)
Exposes a single MCP tool: **`run_sim(num_operators, slotting_strategy)`**

Delegates to the slotting engine, runs the simulation, and returns a structured JSON payload with parameters and KPIs. Error handling ensures the server always returns a valid JSON response rather than crashing, so the LLM can interpret failures and guide the user toward valid inputs.

### `slotting_engine.py` — Slotting Strategy Engine
Generates `product_positions` dictionaries for each of the six strategies evaluated in the thesis (Section 5.3.3 and Appendix A):

`Strategy` Description

`current` Existing warehouse layout — baseline for all comparisons 
`random` Random slot assignment — lower-bound benchmark 
`golden_zone` Frequently picked items placed on floors 2–3 (ergonomic golden zone, fastest pick times) 
`cbs` Class-based storage: top 30% most frequent SKUs in the 30% of locations closest to the depot 
`woi` Weight per Order Index: products with low weight-to-frequency ratio placed closest to the depot 
`cslap` Correlation-based slotting: frequently co-ordered pairs placed in adjacent slots via market-basket analysis (Support, Confidence, Lift) 


### `warehouse_sim.py` — Simulation Engine
Discrete-event simulation built with **SimPy**, modeling the picker-to-parts order picking system at Logistik Unicorp (thesis Section 5.3):

- **Warehouse graph**: directed graph of aisle intersections; shortest paths pre-computed via **Floyd–Warshall**
- **Route optimisation**: **genetic algorithm** minimises travel distance within each order
- **Operator model**: each operator is a SimPy resource (capacity=1); orders queue when all operators are busy
- **Travel time**: distance/3.3 (inches/second)
- **Pick time**: varies by rack floor level (floors 2–3 fastest, floor 7 slowest)
- **Simulation date**: fixed at 29 January 2018 (from the Logistik Unicorp dataset)
- All distances in **inches**

Also contains the coordinate preprocessing pipeline that converts raw rack location codes into simulation coordinates. This pipeline runs only when the script is executed directly, not on import.

### `index.html` — Chat Interface
Single-page web application (HTML + JavaScript + TailwindCSS + Marked.js), implementing the User Interface layer described in thesis Section 5.4.1:
- LLM responses rendered as Markdown (tables, bold, etc.)
- Auto-resizing textarea; Enter to send, Shift+Enter for newline
- Animated loading indicator
- Clears backend conversation history on page load (each browser session starts fresh)

---

## Simulation KPIs

`KPI` Unit Description
`total_distance_inches` inches Cumulative picker travel distance 
`total_hours` hours Simulation makespan 
`average_time_per_order_min` minutes Mean end-to-end order duration
throughput_orders_per_hour` orders/h Orders completed ÷ makespan

> `total_waiting_time_min` is returned by the tool internally but is not surfaced to the user (per system prompt instructions).

---

## Data Files Required

`File` Description
`produits_coords_final.csv` Product-to-coordinate mapping 
`all_orders.csv` Historical order data (`order_number`, `specific_nsn`, `order_entry_date`, `qty`)
`all_specifics.csv` Product catalogue (`specific_nsn`, `weight`, `pick_pack_location`, …)
`all_locations.csv` Warehouse location master (`location`, `row`, `column`, `floor`)

Data provided by Logistik Unicorp. Not included in this repository.

---

## Setup

**Requirements:** Python ≥ 3.13, [uv](https://github.com/astral-sh/uv)

```bash
# Install dependencies
uv sync

# Configure API key 
echo "API_KEY=<your_groq_api_key>" > .env

# First-time only: generate produits_coords_final.csv from raw location data
uv run python warehouse_sim.py

# Start the application
uv run uvicorn app:app --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000`.

---

## Key Dependencies 

Full list in `pyproject.toml`.
w
```
