"""Database-level protection for the audit trail (PostgreSQL). Additive: one function and one trigger, no table is changed.

Inserts are untouched. Deleting a row is refused. Editing a row is refused, except that a row may lose its user link when that user
is deleted (the model's SET_NULL). A transaction that sets `aira.allow_audit_purge = 'on'` (see accounts/audit_immutability.py) is
let through, for throwaway e2e data and test clean-up."""
from django.db import migrations

FORWARD = """
CREATE OR REPLACE FUNCTION accounts_audit_log_guard() RETURNS trigger AS $$
BEGIN
    IF current_setting('aira.allow_audit_purge', true) = 'on' THEN
        IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Audit log rows cannot be deleted';
    END IF;
    IF NEW.user_id IS NOT NULL OR (to_jsonb(NEW) - 'user_id') IS DISTINCT FROM (to_jsonb(OLD) - 'user_id') THEN
        RAISE EXCEPTION 'Audit log rows cannot be edited';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER accounts_audit_log_append_only
    BEFORE UPDATE OR DELETE ON hrms_audit_logs
    FOR EACH ROW EXECUTE FUNCTION accounts_audit_log_guard();
"""

REVERSE = """
DROP TRIGGER IF EXISTS accounts_audit_log_append_only ON hrms_audit_logs;
DROP FUNCTION IF EXISTS accounts_audit_log_guard();
"""


class Migration(migrations.Migration):
    dependencies = [('accounts', '0252_employee_directory_view')]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
