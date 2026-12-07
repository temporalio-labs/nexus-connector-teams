"""The setup page: a localhost-only page for working out the Outbound Connector's
environment variables.

It shows every variable the Outbound Connector reads, from config.PROGRAM, with its help, default and the
value set where it was started (secrets only as set or not set), lets you change them, and tests
them: every check the Outbound Connector makes at startup, the connection to Temporal and the Nexus endpoint,
and a Microsoft Entra token for the bot. It lists the `export` lines to set. It never changes its
own environment and never stores what you type.

    uv run python -m nexus_connector_teams.configui              # then open http://localhost:8090
    uv run python -m nexus_connector_teams.configui --addr localhost:9000

The Outbound Connector never imports this package.
"""
