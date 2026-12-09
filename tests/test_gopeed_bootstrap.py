from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICE_INIT = ROOT / "plugins.v3/cloudsubscribex/bootstrap/service_init.py"
SETTINGS = ROOT / "plugins.v3/cloudsubscribex/bootstrap/settings.py"


def test_default_download_path_is_downloads():
    tree = ast.parse(SETTINGS.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "cross_transfer_download_path":
            assert isinstance(node.value, ast.Constant)
            assert node.value.value == "/downloads"
            return
    raise AssertionError("cross_transfer_download_path default not found")


def test_gopeed_opt_in_refuses_missing_config():
    text = SERVICE_INIT.read_text(encoding="utf-8")
    assert "拒绝回落内置下载器" in text
    assert "Gopeed 开关已开但地址 / 令牌未填" in text
