def configure_sqlite_connection(sender, connection, **kwargs) -> None:
    """Enable foreign keys and WAL mode for SQLite to support concurrent web + Celery access."""
    if connection.vendor != "sqlite":
        return

    db_name = str(connection.settings_dict.get("NAME", ""))
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA foreign_keys=ON;")
        if db_name != ":memory:" and not db_name.startswith("file:memorydb"):
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
