"""Atlas ingestion scripts.

These run OUTSIDE the agent runtime and may use pymongo directly — the
"agents access MongoDB only through MCP" rule binds agents, not batch jobs.
"""
