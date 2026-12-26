"""Prompt variants: named, deliberate changes to the system prompt, applied at run time.

Used to plant a regression for the defect demo without editing the prompt file:
    uv run python -m evals.run_experiment --variant no-internal-submitter-rule --cases s5 e2
"""

from __future__ import annotations

# name -> (exact text to find in the prompt, replacement)
VARIANTS: dict[str, tuple[str, str]] = {
    # Drops the rule that adds an internal submitter as a follower (scenario s5 should fail).
    "no-internal-submitter-rule": (
        (
            "2. `add_followers`: the writer's manager, plus the submitter **only if** `find_user` on the\n"
            "   submitter's email returns a user with `internal: true`."
        ),
        "2. `add_followers`: the writer's manager.",
    ),
}


def apply_variant(prompt: str, name: str | None) -> str:
    """Return the prompt with variant ``name`` applied (unchanged for None).

    Raises if the variant is unknown or its target text is no longer in the prompt, so an edited
    prompt can never silently run unpatched under a variant's name.
    """
    if name is None:
        return prompt
    if name not in VARIANTS:
        raise ValueError(f"unknown prompt variant {name!r}; known: {', '.join(VARIANTS)}")
    old, new = VARIANTS[name]
    if old not in prompt:
        raise ValueError(
            f"prompt variant {name!r}: its target text is not in the prompt (was it edited?)"
        )
    return prompt.replace(old, new, 1)
