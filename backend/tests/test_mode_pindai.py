"""Mode push tidak boleh menelan sesi folder lokal / OneDrive (UAT Bebas 2)."""
from types import SimpleNamespace

import pytest

from app.models.enums import JenisSumber
from app.services.scan_service import mode_pindai

WEB = SimpleNamespace(source_type=JenisSumber.situs_web)
FOLDER = SimpleNamespace(source_type=JenisSumber.folder_lokal)
ODSRC = SimpleNamespace(source_type=JenisSumber.onedrive_public)
OD = "https://contoso-my.sharepoint.com/:f:/g/personal/x/abc"


@pytest.mark.parametrize("backend,source,url,adapter,expected", [
    ("simple_http", WEB, "https://ojk.go.id/id/regulasi/default.aspx", None, "simple_http"),
    ("push", WEB, "https://ojk.go.id/id/regulasi/default.aspx", None, "push"),
    ("push", WEB, "https://peraturan.go.id/", None, "push"),
    ("push", FOLDER, "/data/peraturan", None, "simple_http"),
    ("push", WEB, OD, None, "simple_http"),
    ("push", ODSRC, "https://1drv.ms/f/s!abc", None, "simple_http"),
    ("push", WEB, "https://x.example/", "onedrive_share", "simple_http"),
])
def test_mode_pindai(backend, source, url, adapter, expected):
    assert mode_pindai(backend, source, url, adapter) == expected
