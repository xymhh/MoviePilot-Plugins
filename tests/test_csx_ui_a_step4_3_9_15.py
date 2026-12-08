"""UI 方案 A 第 4 步（3.9.15）：凭证弹窗本地保存、Cron 点选、驱动注册回归。

只做静态断言（读源码文本），不启动浏览器：
- 凭证配置弹窗的“保存”不得再 emit 全局 save；
- CronPicker 用 MP 同款 @vue-js-cron/vuetify，且面板内联（不抢 z-index）；
- P115ClientManager 不得再有连续/重复的 @classmethod 装饰器（classmethod
  object is not callable 的根因）。
"""

import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "frontend", "cloudsubscribex", "src")
DOWNLOAD = os.path.join(SRC, "components", "config", "DownloadTransferPage.vue")
CRON = os.path.join(SRC, "components", "config", "CronPicker.vue")
P115_CLIENT = os.path.join(
    ROOT, "plugins.v3", "cloudsubscribex", "drive", "p115", "client.py"
)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class TestCredentialSheetSave(unittest.TestCase):
    def test_sheet_save_is_local_not_global(self):
        source = _read(DOWNLOAD)
        self.assertIn("saveSheetCredentials", source)
        self.assertNotIn("emit('save')", source, "凭证弹窗不得再触发全局保存")
        self.assertNotIn("二维码为原型占位图", source, "真实扫码走独立弹窗，占位图文案须删")

    def test_sheet_save_posts_only_credentials(self):
        source = _read(DOWNLOAD)
        self.assertIn("plugin/form/", source, "保存前读服务端已存配置做底")
        self.assertIn("Object.assign(payload, updates)", source)
        self.assertIn("config/save", source)
        self.assertIn("account/refresh", source, "保存后必须触发登录验证")
        self.assertIn("登录验证失败", source)


class TestAccountVerifyLogging(unittest.TestCase):
    def test_drive_account_verify_is_logged(self):
        source = _read(os.path.join(
            ROOT, "plugins.v3", "cloudsubscribex", "core", "api", "account.py"
        ))
        self.assertIn("账户验证成功", source)
        self.assertIn("账户验证失败", source)


class TestCronPicker(unittest.TestCase):
    def test_uses_mp_cron_component(self):
        source = _read(CRON)
        self.assertIn("@vue-js-cron/vuetify", source)
        self.assertIn("CronVuetify", source)
        self.assertIn("locale=\"zh-cn\"", source)

    def test_panel_is_inline_not_fullscreen_overlay(self):
        source = _read(CRON)
        self.assertNotIn("class=\"overlay", source, "面板不得盖全屏，否则会挡住 v-menu")
        self.assertNotIn("position: fixed", source)
        self.assertIn("cron-panel", source)


class TestP115ClientClassmethod(unittest.TestCase):
    def test_no_duplicate_classmethod_decorators(self):
        tree = ast.parse(_read(P115_CLIENT))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            names = []
            for decorator in node.decorator_list:
                if isinstance(decorator, ast.Name):
                    names.append(decorator.id)
                elif isinstance(decorator, ast.Attribute):
                    names.append(decorator.attr)
            self.assertLessEqual(
                names.count("classmethod"), 1,
                f"{node.name} 有重复 @classmethod（classmethod object is not callable 根因）",
            )


if __name__ == "__main__":
    unittest.main()
