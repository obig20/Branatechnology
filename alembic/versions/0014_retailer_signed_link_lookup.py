"""
0014_retailer_signed_link_lookup

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-29 11:25:00.000000

Adds a narrow SECURITY DEFINER lookup function (`lookup_retailer_for_signed_link`)
owned by `auth_lookup_role` so unauthenticated HMAC-signed customer statement links
(`/#/shop/{retailer_id}?sig=...`) can resolve the retailer's tenant_id and verify
the HMAC signature cleanly under PostgreSQL FORCE ROW LEVEL SECURITY.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    conn.execute(sa.text("""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'auth_lookup_role') THEN
                GRANT SELECT (id, tenant_id, name) ON retailers TO auth_lookup_role;
            END IF;
        END
        $$;
    """))

    conn.execute(sa.text("""
        CREATE OR REPLACE FUNCTION lookup_retailer_for_signed_link(p_retailer_id uuid)
        RETURNS TABLE (
            id uuid,
            tenant_id uuid,
            name text
        )
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT
                r.id,
                r.tenant_id,
                r.name
            FROM retailers r
            WHERE r.id = p_retailer_id
            LIMIT 1;
        $$;
    """))

    conn.execute(sa.text("""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'auth_lookup_role') THEN
                BEGIN
                    IF current_user <> 'auth_lookup_role'
                       AND NOT pg_has_role(current_user, 'auth_lookup_role', 'SET') THEN
                        GRANT auth_lookup_role TO CURRENT_USER;
                    END IF;
                    GRANT USAGE, CREATE ON SCHEMA public TO auth_lookup_role;
                    ALTER FUNCTION lookup_retailer_for_signed_link(uuid) OWNER TO auth_lookup_role;
                    REVOKE CREATE ON SCHEMA public FROM auth_lookup_role;
                EXCEPTION WHEN insufficient_privilege THEN
                    RAISE NOTICE 'Skipping auth_lookup_role ownership transfer for non-admin role %', current_user;
                END;
            END IF;
        END
        $$;

        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'app') THEN
                GRANT EXECUTE ON FUNCTION lookup_retailer_for_signed_link(uuid) TO app;
            END IF;
        END
        $$;
    """))


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DROP FUNCTION IF EXISTS lookup_retailer_for_signed_link(uuid)"))
    conn.execute(sa.text("""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'auth_lookup_role') THEN
                REVOKE SELECT ON retailers FROM auth_lookup_role;
            END IF;
        END
        $$;
    """))
