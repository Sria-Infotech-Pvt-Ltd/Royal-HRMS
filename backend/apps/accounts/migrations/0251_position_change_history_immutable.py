"""Position change history can only be added to: PostgreSQL itself refuses to change or delete a row. Creates a function and a
trigger, nothing else. (TRUNCATE is not covered on purpose: only test databases use it.)"""
from django.db import migrations

FORWARD = """
CREATE OR REPLACE FUNCTION hrms_position_change_history_block_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Position change history cannot be changed or deleted';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER position_change_history_immutable
    BEFORE UPDATE OR DELETE ON hrms_position_change_history
    FOR EACH ROW EXECUTE FUNCTION hrms_position_change_history_block_mutation();
"""

REVERSE = """
DROP TRIGGER IF EXISTS position_change_history_immutable ON hrms_position_change_history;
DROP FUNCTION IF EXISTS hrms_position_change_history_block_mutation();
"""


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0250_position_change_workflow'),
    ]

    operations = [
        migrations.RunSQL(FORWARD, REVERSE),
    ]
