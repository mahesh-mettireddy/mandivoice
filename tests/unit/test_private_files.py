import os
from secrets import token_urlsafe

import pytest

from adapters.private_files import private_bytes, private_text


def test_private_file_rejects_unreadable_unsafe_and_ambiguous_inputs(tmp_path,monkeypatch):
    fixture=tmp_path/"key"
    token=token_urlsafe()
    fixture.write_text(token+"\n")
    fixture.chmod(0o600)
    monkeypatch.setenv("MV_FIXTURE_FILE",str(fixture))
    assert private_text("MV_FIXTURE_FILE")==token
    with pytest.raises(ValueError):
        private_bytes("MV_FIXTURE_FILE",4)
    for content in (token+"\nsecond",token+"\0",token+" ", ""):
        fixture.write_text(content)
        with pytest.raises(ValueError) as error:
            private_text("MV_FIXTURE_FILE")
        assert token not in str(error.value)
    fixture.write_text(token)
    fixture.chmod(0o640)
    with pytest.raises(ValueError):
        private_text("MV_FIXTURE_FILE")
    fixture.chmod(0o400)
    (tmp_path/"link").symlink_to(fixture)
    os.mkfifo(tmp_path/"pipe",mode=0o600)
    for path in ("key",tmp_path/"link",tmp_path/"pipe",tmp_path):
        monkeypatch.setenv("MV_FIXTURE_FILE",str(path))
        with pytest.raises(ValueError):
            private_text("MV_FIXTURE_FILE")
