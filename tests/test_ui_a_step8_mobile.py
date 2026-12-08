from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "frontend/cloudsubscribex/src/components/Config.vue"
SECTION = ROOT / "frontend/cloudsubscribex/src/components/config/ConfigSection.vue"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_mobile_config_uses_100dvh():
    text = _read(CONFIG)
    # ≤960px mobile block should use 100dvh (not 92dvh)
    assert "height: 100dvh;" in text
    assert "max-height: 100dvh;" in text
    # desktop rule must remain unchanged
    assert "calc(100dvh - 80px)" in text


def test_seg_pill_icon_text_alignment_rules():
    text = _read(SECTION)
    assert "display:inline-flex; align-items:center; justify-content:center; gap:6px; height:32px; min-height:32px; padding:0 12px; line-height:1;" in text
    assert ".subtab-seg .seg button.active{ font-weight:560; }" in text
    assert ".subtab-seg .seg .v-icon{ flex:none; margin:0; }" in text


def test_mobile_group_header_grid_layout():
    text = _read(SECTION)
    assert "@media (max-width: 700px)" in text
    assert 'grid-template-areas:"icon title right" "hint hint hint"' in text
    assert ".sgroup-head .gsub{ grid-area:hint; margin-left:0; text-align:left; white-space:normal; width:100%; }" in text
    assert ".sgroup-head h3{ grid-area:title; margin:0; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }" in text
