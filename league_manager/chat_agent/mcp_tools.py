"""Allowlisted tool surface for the chat agent.

A real MCP server registers these names with the opencode server. The handlers
live in the Django app, which owns credentials, identity, validation and audit;
the model never receives tools, tokens or database access of its own.
"""

ALLOWED_TOOLS = frozenset(
    {
        "help.search",
        "data.lookup",
        "ticket.create_draft",
        "ticket.commit",
        "ticket.undo",
    }
)


def validate_tool_call(name, payload):
    """Reject unknown tools and malformed calls before any handler runs."""
    return name in ALLOWED_TOOLS and isinstance(payload, dict)
