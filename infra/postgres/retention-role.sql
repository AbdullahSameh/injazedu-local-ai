-- PF-M6b (MTD-16/17). Run as the cluster superuser once in each database.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ai_retention') THEN
        CREATE ROLE ai_retention NOLOGIN;
    END IF;
END;
$$;

GRANT ai_retention TO ai_migrator;
GRANT USAGE, CREATE ON SCHEMA public TO ai_retention;

SELECT 'ai_retention ready';
