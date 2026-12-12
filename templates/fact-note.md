---
type: fact
subject: "[[Entity name]]"
claim: "One declarative sentence. What is true about this subject."
provenance: user_stated
# Provenance options:
#   user_stated    — the user said this directly in conversation
#   agent_verified — agent confirmed via tool call / terminal
#   agent_inferred — agent derived from other facts
#   web_untrusted  — came from a web page (can NEVER become user_stated without explicit approval)
confidence: high
# high | medium | low
valid_from: YYYY-MM-DD
valid_to:
# Leave empty while the fact is active.
# Set to YYYY-MM-DD to close (superseded or no longer true).
superseded_by:
# Filename (no .md) of the replacement fact note, if this was replaced.
last_confirmed: YYYY-MM-DD
pinned: false
# pinned: true exempts this fact from the sleep cycle's stale-flag check.
---

<!-- Optional body: bullet points expanding the claim. Keep concise. -->
