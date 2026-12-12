"""Market, supply, demand and private tasks."""
from pathlib import Path
from alembic import op
revision="002"
down_revision="001"
tables="commodities commodity_aliases varieties market_observations listings produce_drafts buyer_goals goal_suppliers demands quote_batches quote_rows conversations turns".split()

def upgrade()->None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".sql").read_text())
    for table in tables:
        op.execute(f"ALTER TABLE {table} ADD created_at timestamptz NOT NULL DEFAULT clock_timestamp(), ADD updated_at timestamptz NOT NULL DEFAULT clock_timestamp()")

def downgrade()->None:
    op.execute("DROP TABLE "+", ".join(tables))
    op.execute("DROP DOMAIN positive_quantity,positive_rate,money_value")
