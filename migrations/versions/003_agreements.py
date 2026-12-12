"""Human authorization and append-only agreement ledger."""
from pathlib import Path
from alembic import op
revision="003"
down_revision="002"
tables="offers offer_terms proposals partial_consents offer_approvals agreements idempotency activity_events".split()

def upgrade()->None:
    sql=Path(__file__).with_suffix(".sql").read_text()
    setup,guards=sql.split("CREATE INDEX recipient_events")
    op.get_bind().exec_driver_sql(setup)
    for table in tables:
        op.execute(f"ALTER TABLE {table} ADD created_at timestamptz NOT NULL DEFAULT clock_timestamp()")
        if table in ("offers","proposals","partial_consents"):
            op.execute(f"ALTER TABLE {table} ADD updated_at timestamptz NOT NULL DEFAULT clock_timestamp()")
    op.get_bind().exec_driver_sql("CREATE INDEX recipient_events"+guards)
    for table in ("offer_terms","offer_approvals","agreements","activity_events"):
        op.execute(f"CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION deny_rewrite()")
    for table in ("offers","proposals","partial_consents","idempotency","listings","buyer_goals"):
        op.execute(f"CREATE TRIGGER retain BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION deny_rewrite()")

def downgrade()->None:
    op.execute("DROP TABLE "+", ".join(tables))
    op.execute("DROP TRIGGER retain ON listings")
    op.execute("DROP TRIGGER retain ON buyer_goals")
    op.execute("DROP TRIGGER listing_identity ON listings")
    op.execute("DROP FUNCTION deny_rewrite(),immutable_fields()")
