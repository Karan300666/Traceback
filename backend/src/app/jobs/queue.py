import procrastinate

from app.core.config import get_settings

WORKER_CONCURRENCY = 4

queue = procrastinate.App(
    connector=procrastinate.PsycopgConnector(
        conninfo=get_settings().queue_database_url.get_secret_value(),
        min_size=1,
        # One per concurrent job, one held by the worker's LISTEN, one spare for fetching.
        max_size=WORKER_CONCURRENCY + 2,
        # Neon closes idle connections: retire ours first. (Procrastinate already sets the
        # pool's `check`, which replaces any connection found dead when it is handed out.)
        max_idle=120,
        max_lifetime=1800,
    ),
    import_paths=["app.jobs.tasks"],
)
