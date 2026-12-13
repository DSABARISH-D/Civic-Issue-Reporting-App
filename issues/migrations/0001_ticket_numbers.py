from django.db import migrations


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.RunSQL(
            sql="""
                CREATE SEQUENCE civic_ticket_seq;
                CREATE FUNCTION next_civic_ticket() RETURNS text
                LANGUAGE sql VOLATILE AS $$
                    SELECT 'CIV-' ||
                        to_char(statement_timestamp() AT TIME ZONE 'Asia/Kolkata', 'YYYY') ||
                        '-' || lpad(n, greatest(6, length(n)), '0')
                    FROM (SELECT nextval('civic_ticket_seq')::text AS n) AS ticket
                $$;
            """,
            reverse_sql="""
                DROP FUNCTION next_civic_ticket();
                DROP SEQUENCE civic_ticket_seq;
            """,
        )
    ]
