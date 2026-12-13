from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("issues", "0003_assignment_and_duplicate_checks")]

    operations = [
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION check_repair_feedback() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    PERFORM 1 FROM issues_issue
                    WHERE id = NEW.issue_id AND status = 'closed'
                      AND reported_by_id = NEW.reporter_id
                    FOR SHARE;
                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Only the reporter can rate a closed repair'
                            USING ERRCODE = 'check_violation';
                    END IF;
                    RETURN NEW;
                END $$;

                CREATE TRIGGER repair_feedback
                BEFORE INSERT OR UPDATE OF issue_id, reporter_id ON issues_feedback
                FOR EACH ROW EXECUTE FUNCTION check_repair_feedback();
            """,
            reverse_sql="""
                DROP TRIGGER repair_feedback ON issues_feedback;
                DROP FUNCTION check_repair_feedback();
            """,
        ),
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION check_public_vote() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    PERFORM 1 FROM issues_issue i
                    JOIN accounts_user u ON u.id = NEW.citizen_id
                    WHERE i.id = NEW.issue_id AND i.is_public
                      AND u.is_active AND u.role = 'citizen'
                    FOR SHARE OF i, u;
                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Only citizens can vote on public issues'
                            USING ERRCODE = 'check_violation';
                    END IF;
                    RETURN NEW;
                END $$;

                CREATE TRIGGER public_vote
                BEFORE INSERT OR UPDATE OF issue_id, citizen_id ON issues_issuevote
                FOR EACH ROW EXECUTE FUNCTION check_public_vote();
            """,
            reverse_sql="""
                DROP TRIGGER public_vote ON issues_issuevote;
                DROP FUNCTION check_public_vote();
            """,
        ),
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION check_evidence_event() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    PERFORM 1 FROM issues_statushistory
                    WHERE id = NEW.event_id AND status = 'resolved'
                    FOR SHARE;
                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Evidence belongs to a resolution event'
                            USING ERRCODE = 'check_violation';
                    END IF;
                    RETURN NEW;
                END $$;

                CREATE TRIGGER evidence_event
                BEFORE INSERT OR UPDATE OF event_id ON issues_resolutionevidence
                FOR EACH ROW EXECUTE FUNCTION check_evidence_event();
            """,
            reverse_sql="""
                DROP TRIGGER evidence_event ON issues_resolutionevidence;
                DROP FUNCTION check_evidence_event();
            """,
        ),
    ]
