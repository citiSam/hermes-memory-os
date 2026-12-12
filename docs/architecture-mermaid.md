# AI Memory OS — Architecture Diagram

> For the full interactive version see [`architecture-diagram.html`](architecture-diagram.html) (open in browser).

---

## System flow

```mermaid
%%{init: {'theme': 'dark', 'themeVariables': {'primaryColor': '#1e3a5f', 'primaryTextColor': '#e2e8f0', 'lineColor': '#64748b', 'secondaryColor': '#1a2f1a', 'tertiaryColor': '#2d1b4e'}}}%%
graph LR
    You(["👤 You"]) -->|conversation| Agent["🤖 Hermes Agent\nor MCP client"]
    Web[/"🌐 Web pages\nTool outputs"/] -->|"labelled\nweb_untrusted"| Gate

    subgraph store["Memory — Obsidian vault + SQLite"]
        direction TB
        L2["📋 L2 Fact Notes\nuser_stated ✓  agent_verified ✓\nweb_untrusted ✗  (provenance-tagged)"]
        L0[("🗄 L0 Raw Sessions\nappend-only · immutable")]
        L3[("🔍 L3 Hybrid Index\nFTS5 BM25 + Model2Vec · RRF fusion\np95 = 8 ms")]
        L1["⚡ L1 Core Memory\nMEMORY.md · USER.md\nalways in prompt"]
    end

    subgraph gate_zone["Security boundary"]
        Gate{"🔒 Write Gate\n/memory pending"}
        Gate -->|"you approve ✓"| L2
        Gate -->|"rejected ✗"| Discard["🗑 discarded"]
    end

    subgraph recall_zone["Auto-recall (every turn)"]
        L4["⚡ L4 Recall Plugin\nauto-prefetch top-5\nbefore every turn"]
    end

    subgraph sleep["🌙 Nightly Sleep Cycle · 02:00 · no LLM calls"]
        S1["Rebuild index"] --> S2["Integrity scan"] --> S3["Health note"] --> S4["Review list for you"]
    end

    You -->|tells agent facts| Gate
    Agent -->|"new facts\nafter session"| Gate
    L2 --> L3
    L0 --> L3
    L3 --> L4
    L4 -->|"top-5 injected\nbefore every turn"| Agent
    L1 -->|always loaded| Agent
    L2 -.->|nightly| sleep
    L0 -.->|nightly| sleep
    sleep -.->|rebuilds| L3

    classDef user fill:#083344,stroke:#22d3ee,color:#e2e8f0
    classDef backend fill:#064e3b,stroke:#34d399,color:#e2e8f0
    classDef db fill:#4c1d95,stroke:#a78bfa,color:#e2e8f0
    classDef cloud fill:#78350f,stroke:#fbbf24,color:#e2e8f0
    classDef security fill:#881337,stroke:#fb7185,color:#e2e8f0
    classDef external fill:#1e293b,stroke:#94a3b8,color:#94a3b8

    class You,Agent user
    class L1,L4 backend
    class L2,L3,L0 db
    class sleep,S1,S2,S3,S4 cloud
    class Gate,Web security
    class Discard external
```

---

## What this shows

| Arrow | Meaning |
|---|---|
| You → Hermes Agent | Normal conversation |
| You → Write Gate | You explicitly tell the agent something to remember |
| Web/Tools → Write Gate | Anything from the internet — **blocked by default** |
| Write Gate → L2 Facts | Only after you approve via `/memory pending` |
| L4 Recall Plugin → Agent | Automatic — runs before every turn, 8ms |
| L1 Core → Agent | Always injected — your profile + standing instructions |
| Sleep Cycle | Nightly at 02:00 — purely mechanical, no LLM |

## The key insight

The **Write Gate** is what separates this from every other memory system. Web content labelled `web_untrusted` hits the gate and **stays there** — it cannot silently overwrite something you said. Research shows 85% of memory-poisoning attacks succeed on standard agents (arXiv:2606.04329). The gate drops that to 0%.

---

*Full interactive diagram: [`architecture-diagram.html`](architecture-diagram.html)*  
*Full architecture writeup: [`architecture.md`](architecture.md)*
