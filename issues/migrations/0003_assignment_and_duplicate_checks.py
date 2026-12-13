from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_user_department"),
        ("issues", "0002_initial"),
    ]

    # These checks read other rows, which a PostgreSQL CHECK constraint cannot do.
    operations = [
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION check_assignment_team() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    PERFORM 1 FROM issues_issue i
                    JOIN accounts_user u ON u.department_id = i.department_id
                    JOIN departments_department d ON d.id = i.department_id
                    WHERE i.id = NEW.issue_id AND i.department_id = NEW.department_id
                      AND u.id = NEW.worker_id AND u.role = 'worker'
                      AND u.is_active AND d.is_active
                    FOR SHARE OF i, u, d;
                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Choose an active worker from the issue department'
                            USING ERRCODE = 'check_violation';
                    END IF;
                    RETURN NEW;
                END $$;

                CREATE TRIGGER assignment_team
                BEFORE INSERT OR UPDATE ON issues_assignment
                FOR EACH ROW WHEN (NEW.ended_at IS NULL)
                EXECUTE FUNCTION check_assignment_team();
            """,
            reverse_sql="""
                DROP TRIGGER assignment_team ON issues_assignment;
                DROP FUNCTION check_assignment_team();
            """,
        ),
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION check_duplicate_link() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    IF TG_OP = 'UPDATE' AND OLD.duplicate_of_id = NEW.duplicate_of_id THEN
                        RETURN NEW;
                    END IF;

                    -- Existing links survive the original repair being closed.
                    PERFORM 1 FROM issues_issue
                    WHERE id = NEW.duplicate_of_id
                      AND status IN ('submitted', 'under_review', 'verified', 'assigned', 'in_progress')
                    FOR UPDATE;
                    IF NOT FOUND OR EXISTS (
                        SELECT 1 FROM issues_issue WHERE duplicate_of_id = NEW.id
                    ) THEN
                        RAISE EXCEPTION 'Link directly to an open original'
                            USING ERRCODE = 'check_violation';
                    END IF;
                    RETURN NEW;
                END $$;

                CREATE TRIGGER duplicate_link
                BEFORE INSERT OR UPDATE OF duplicate_of_id ON issues_issue
                FOR EACH ROW WHEN (NEW.duplicate_of_id IS NOT NULL)
                EXECUTE FUNCTION check_duplicate_link();
            """,
            reverse_sql="""
                DROP TRIGGER duplicate_link ON issues_issue;
                DROP FUNCTION check_duplicate_link();
            """,
        ),
    ]
