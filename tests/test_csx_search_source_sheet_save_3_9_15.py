from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "frontend/cloudsubscribex/src/components/config/SearchChannelsPage.vue"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _template(text: str) -> str:
    return text.split("<script setup>", 1)[0]


def _save_fn(text: str) -> str:
    start = text.index("async function saveSheetSource()")
    end = text.index("function openSourceRow(value)", start)
    return text[start:end]


def test_sheet_save_button_calls_scoped_save_not_global_save():
    """搜索源 SHEET 点保存只存当前源，不触发插件全局保存。

    旧行为：SHEET 保存按钮是 @click="emit('save')"，一路冒泡经
    SearchTab 到 Config.vue 的 save()，存整份 config 还弹全局
    “配置已保存并生效”——与第 4 步凭证弹窗是同类问题。
    修法：按钮改调本页的 saveSheetSource，模板里不再有 emit('save')。
    """
    text = _read(PAGE)
    template = _template(text)
    assert "@click=\"saveSheetSource\"" in template
    assert "@click=\"emit('save')\"" not in template
    assert "emit('save')" not in template
    assert "async function saveSheetSource()" in text


def test_sheet_save_only_writes_current_source_keys():
    """作用域保存只覆盖当前源的字段键，底是服务端已保存配置。

    像第 4 步 saveSheetCredentials 一样：先 GET plugin/form 拿服务端
    底稿，只把当前源的键盖上去再 POST config/save；页面里其它未保存
    的改动不会被带进去，成功后本地也只回写这些键。
    """
    text = _read(PAGE)
    fn = _save_fn(text)
    assert "const source = sheetSource.value" in fn
    assert "sourceGroups(source)" in fn
    assert "startsWith(\"test_\")" in fn
    assert "plugin/form/${props.pluginId}" in fn
    assert "plugin/${props.pluginId}/config/save" in fn
    assert "Object.assign(payload, updates)" in fn
    assert "Object.assign(props.config, updates)" in fn
    assert "sheetVisible.value = false" in fn


def test_sheet_save_skips_test_rows_and_source_enable_key():
    """测试行与源自身启用键不进保存：测试行不是配置，启用态在渠道库。"""
    text = _read(PAGE)
    fn = _save_fn(text)
    assert "startsWith(\"test_\")" in fn
    assert "String(source || \"\").toLowerCase()" in fn


def test_sheet_save_notifies_scoped_message_not_global_toast():
    """成功只报“某源 配置已保存”，不发全局“配置已保存并生效”。"""
    text = _read(PAGE)
    fn = _save_fn(text)
    assert "displaySourceTitle(source)} 配置已保存" in fn
    # 成功提示必须是作用域内的那句，不能是全局保存的 toast 文案
    #（文件头注释里提到旧行为的全局 toast 文案不算，只查函数体）。
    assert "配置已保存并生效" not in fn


def test_sheet_save_button_disabled_while_saving():
    """保存中按钮禁用，避免重复提交。"""
    text = _read(PAGE)
    template = _template(text)
    assert ":disabled=\"savingSheet\"" in template
    assert "const savingSheet = ref(false)" in text
    assert "savingSheet.value = true" in _save_fn(text)
    assert "savingSheet.value = false" in _save_fn(text)
