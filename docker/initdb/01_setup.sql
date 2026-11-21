
-- Daily Close Docker test database initialization.
-- This script runs as the postgres superuser.

-- Create a restricted application account.
CREATE ROLE app
    WITH LOGIN
    PASSWORD 'testpass'
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOBYPASSRLS;

-- Allow application database access.
GRANT CONNECT, TEMPORARY
    ON DATABASE dailyclose_test TO app;

-- Allow access to the public schema.
GRANT USAGE ON SCHEMA public TO app;

-- Automatically grant permissions on tables created
-- by the postgres migration administrator.
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app;

-- Automatically grant permissions on sequences.
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO app;
