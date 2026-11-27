"""What counts as naming a model endpoint: the one list both architecture lints read (ARC-5,
TST-6, INV-1; T-ONE-DOOR-ENDPOINTS, 19 Nov 2026).

`tests/unit/test_llm.py` scans `courant/` and `scripts/` outside `courant/llm/` for it, line by
line (TST-6: only the door may address a model endpoint). `tests/unit/test_public_verdict_path.py`
scans the string literals of the verdict's path for it (INV-1). Each keeps its own scope and
its own excusals; neither keeps a list of its own, so a needle added here is guarded by both.

This module imports nothing, so it goes to the public repository with the public test.
"""

from __future__ import annotations

#: A model provider's endpoint, as a string a module would build a request from: the vendors'
#: API hosts and the two request shapes (an OpenAI-style completion path, an SDK call).
MODEL_ENDPOINTS = ("openrouter.ai", "api.anthropic.com", "api.openai.com",
                   "generativelanguage.googleapis.com", "api.cohere.ai", "api.mistral.ai",
                   "api.groq.com", "chat/completions", "messages.create")
