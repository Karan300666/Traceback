import procrastinate

from app.core.config import get_settings

queue = procrastinate.App(
    connector=procrastinate.PsycopgConnector(
        conninfo=get_settings().queue_database_url.get_secret_value(),
        min_size=1,
        max_size=4,
    ),
    import_paths=["app.jobs.tasks"],
)