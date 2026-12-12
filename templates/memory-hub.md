# Memory Hub

> Single entry point for all provenance-tagged fact notes. Link every new fact note here.

## Active facts

```dataview
TABLE claim, provenance, last_confirmed
FROM "03-Areas/Memory/facts"
WHERE type = "fact" AND !valid_to
SORT last_confirmed DESC
```

> No Dataview? List links manually below.

## By subject

- [[facts/example-hardware]] — hardware, CPU, RAM
- [[facts/example-preferences]] — user preferences
- [[facts/example-projects]] — active projects

## Closed facts

```dataview
TABLE claim, valid_to, superseded_by
FROM "03-Areas/Memory/facts"
WHERE type = "fact" AND valid_to
SORT valid_to DESC
```

---

*Maintained by sleep_cycle.py — last rebuilt: see [[01-Daily/]]*
