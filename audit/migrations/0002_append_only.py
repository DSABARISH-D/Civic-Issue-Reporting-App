from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]
    operations = [
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION protect_audit_entry() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    RAISE EXCEPTION 'Audit entries are append only'
                        USING ERRCODE = 'integrity_constraint_violation';
                END $$;

                CREATE TRIGGER protect_audit_log
                BEFORE UPDATE OR DELETE ON audit_auditlog
                FOR EACH ROW EXECUTE FUNCTION protect_audit_entry();
            """,
            reverse_sql="""
                DROP TRIGGER protect_audit_log ON audit_auditlog;
                DROP FUNCTION protect_audit_entry();
            """,
        )
    ]
