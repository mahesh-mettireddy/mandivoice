import pytest

from app import db as dbm
from app import clock
from app.config import settings


@pytest.fixture()
def conn(tmp_path):
    settings.data_dir = tmp_path
    c = dbm.connect(tmp_path / "app.db")
    dbm.migrate(c)
    yield c
    c.close()
    clock.set_fixed(None)
