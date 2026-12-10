"""dev.30 标题守卫强证据放行：资源标题正确 + 包内目标季集号。"""
import os, re, sys, unittest
from types import SimpleNamespace
from plugin_env import install_app_mocks, load_module, register_module
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugins_v3_path = os.path.join(project_root, "plugins.v3")
if plugins_v3_path not in sys.path:
    sys.path.insert(0, plugins_v3_path)
install_app_mocks("app.core.metainfo", "app.log")
def _fake_metainfo(name):
    text = str(name or "").strip()
    for ext in (".mkv", ".mp4", ".avi", ".ts"):
        if text.lower().endswith(ext):
            text = text[:-len(ext)]
            break
    season = episode = year = None
    m = re.search(r"[Ss](\d{1,2})[Ee](\d{1,4})", text)
    if m:
        season, episode = int(m.group(1)), int(m.group(2))
        text = text[:m.start()] + " " + text[m.end():]
    ym = re.search(r"(?:19|20)\d{2}", text)
    if ym:
        year = ym.group(0)
        text = text[:ym.start()] + " " + text[ym.end():]
    text = re.sub(r"[ ._~\-]+", " ", text).strip()
    return SimpleNamespace(cn_name=text or None, en_name=None, original_name=None, year=year, type="tv", begin_season=season, begin_episode=episode)
register_module("app.core.metainfo", MetaInfo=_fake_metainfo)
install_app_mocks("cloudsubscribex", "cloudsubscribex.utils", "cloudsubscribex.search")
load_module("cloudsubscribex.utils.file_parser", "plugins.v3/cloudsubscribex/utils/file_parser.py")
load_module("cloudsubscribex.search_core.matching", "plugins.v3/cloudsubscribex/search_core/matching.py")
FileMatcher = load_module("cloudsubscribex.utils.file_matcher", "plugins.v3/cloudsubscribex/utils/file_matcher.py").FileMatcher
MEDIA = SimpleNamespace(title="云初令", en_title=None, original_title=None, original_name=None, names=[], year="2026", type="tv")
OTHER = SimpleNamespace(title="另一部剧", en_title=None, original_title=None, original_name=None, names=[], year="2026", type="tv")
class ResourceTitleStrongEvidence(unittest.TestCase):
    def _files(self, root, eps, title="云初令"):
        return [{"name": f"{root}/{title} - S01E{e:02d}.mkv", "_relative_path": f"{root}/{title} - S01E{e:02d}.mkv", "is_dir": False} for e in eps]
    def test_emoji_root_with_correct_resource_title_passes(self):
        files = self._files("🌧️.🌧️", [6,7,8])
        self.assertFalse(FileMatcher.share_title_mismatch(files, MEDIA, "云初令（2026）IQ 4K 杜比环绕声 内封简中 首更05集", 1))
    def test_obfuscated_root_with_correct_resource_title_passes(self):
        files = self._files("Yun衤刀ling（2026）", [6,7,8])
        self.assertFalse(FileMatcher.share_title_mismatch(files, MEDIA, "云初令 (2026)古装 虞书欣 4K60FPS 更新05集", 1))
    def test_other_show_root_with_target_resource_title_blocked(self):
        files = [{"name": f"另一部剧 - S01E{e:02d}.mkv", "_relative_path": f"另一部剧 - S01E{e:02d}.mkv", "is_dir": False} for e in [6,7,8]]
        # 标题写着目标剧，但分享根目录明确是另一部剧：强证据规则不能放行。
        self.assertTrue(FileMatcher.share_title_mismatch(files, MEDIA, "云初令（2026）4K 更新05集", 1))
