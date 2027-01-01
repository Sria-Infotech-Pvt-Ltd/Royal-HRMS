"""Audit rows are append-only in the database (migration 0253): no row can be edited or deleted, except that a deleted user's rows lose
their user link (the SET_NULL the model asks for). Maintenance that genuinely must purge rows (a throwaway e2e database, a test's
clean slate) calls `allow_purge_in_this_transaction()` first. This guards against application code, the admin site and the ORM; it is
not a substitute for a database role without UPDATE/DELETE rights on the table."""
from django.db import connection


def allow_purge_in_this_transaction() -> None:
    """Lets the current transaction (and only it) delete or edit audit rows. Must be called inside `transaction.atomic()`."""
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL aira.allow_audit_purge = 'on'")
