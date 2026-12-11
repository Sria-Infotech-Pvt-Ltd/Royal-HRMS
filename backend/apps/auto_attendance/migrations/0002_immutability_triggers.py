"""Database-level immutability for evidence tables (PostgreSQL). Additive: creates functions and triggers only."""
from django.db import migrations

FORWARD = """
CREATE OR REPLACE FUNCTION auto_attendance_block_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Smart Geo Attendance evidence in % is immutable', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER auto_attendance_event_immutable
    BEFORE UPDATE OR DELETE ON auto_attendance_event
    FOR EACH ROW EXECUTE FUNCTION auto_attendance_block_mutation();

CREATE TRIGGER auto_attendance_daily_authorization_immutable
    BEFORE UPDATE OR DELETE ON auto_attendance_daily_authorization
    FOR EACH ROW EXECUTE FUNCTION auto_attendance_block_mutation();

CREATE TRIGGER auto_attendance_correction_immutable
    BEFORE UPDATE OR DELETE ON auto_attendance_correction
    FOR EACH ROW EXECUTE FUNCTION auto_attendance_block_mutation();

CREATE OR REPLACE FUNCTION auto_attendance_geofence_version_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Geofence history is immutable';
    END IF;
    IF (NEW.branch_id, NEW.latitude, NEW.longitude, NEW.radius_meters, NEW.is_active, NEW.timezone, NEW.effective_from)
       IS DISTINCT FROM
       (OLD.branch_id, OLD.latitude, OLD.longitude, OLD.radius_meters, OLD.is_active, OLD.timezone, OLD.effective_from) THEN
        RAISE EXCEPTION 'Geofence history is immutable (only valid_to may be set)';
    END IF;
    IF OLD.valid_to IS NOT NULL AND NEW.valid_to IS DISTINCT FROM OLD.valid_to THEN
        RAISE EXCEPTION 'Geofence history is immutable (valid_to already set)';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER auto_attendance_geofence_version_immutable
    BEFORE UPDATE OR DELETE ON auto_attendance_branch_geofence_version
    FOR EACH ROW EXECUTE FUNCTION auto_attendance_geofence_version_guard();
"""

REVERSE = """
DROP TRIGGER IF EXISTS auto_attendance_geofence_version_immutable ON auto_attendance_branch_geofence_version;
DROP TRIGGER IF EXISTS auto_attendance_correction_immutable ON auto_attendance_correction;
DROP TRIGGER IF EXISTS auto_attendance_daily_authorization_immutable ON auto_attendance_daily_authorization;
DROP TRIGGER IF EXISTS auto_attendance_event_immutable ON auto_attendance_event;
DROP FUNCTION IF EXISTS auto_attendance_geofence_version_guard();
DROP FUNCTION IF EXISTS auto_attendance_block_mutation();
"""


class Migration(migrations.Migration):
    dependencies = [('auto_attendance', '0001_initial')]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
