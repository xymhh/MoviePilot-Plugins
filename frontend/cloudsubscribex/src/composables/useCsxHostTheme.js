// 3.8.1：宿主主题同步。
// MoviePilot 宿主把主题写在 <html data-theme="dark|purple|transparent|...">
// 上，但联邦 CSS 过滤（vite.config 的 vuetify-filter 与 §8.3 门禁）会
// 删掉所有 `html[...]` 开头的选择器——主题里直接写
// `html[data-theme="dark"] .csx-scope` 的暗色/透明覆盖在构建后根本不存在
// （3.8.0 dist 实测：零条 `csx-scope[data-csx-theme` 规则）。
// 所以主题只用过滤安全的 `.csx-scope[data-csx-theme="dark"]` /
// `.csx-scope[data-csx-transparent="true"]` 选择器，由本 composable 把
// 宿主 html[data-theme] 同步到 scope 根元素上（CsxWindow 与 Config
// 各挂一个，监听 data-theme 变化）。
//
// 3.8.2：弹层隔离（照抄 115STRM 的 useThemeAdapter.dialogContentClass）。
// v-dialog / v-menu 会 teleport 到 scope 之外的 body 下，.csx-scope 的
// 变量定义够不着它们——以前 `.csx-dialog-overlay` 的暗色/透明规则写了
// 却没有任何弹层挂这个类，弹层拿的是宿主全套 Vuetify 主题色。本模块
// 增加共享响应式主题状态 + dialogContentClass（csx-dialog-overlay +
// csx-mode-dark/light [+ csx-mode-transparent]），所有 v-dialog 用
// `:content-class="dialogContentClass"` 挂上；主题切换时 computed
// 跟着变，打开中的弹层也实时换肤。状态与 MutationObserver 是模块级
// 单例：窗口、配置页与各弹层共用一份，不再每个挂载点各建一个 observer。
import { computed, onMounted, onUnmounted, reactive } from "vue";

// 共享主题状态：light/dark + 是否透明壁纸主题。
const _state = reactive({ theme: "light", transparent: false });
let _observer = null;

function readHostTheme() {
  try {
    const html = document?.documentElement?.dataset?.theme || "";
    if (html) return String(html).toLowerCase();
    return String(document?.body?.dataset?.theme || "").toLowerCase();
  } catch (_) {
    return "";
  }
}

function syncStateFromDom() {
  if (typeof document === "undefined") return;
  const theme = readHostTheme();
  _state.theme = theme === "dark" || theme === "purple" ? "dark" : "light";
  _state.transparent = theme === "transparent";
}

function ensureObserver() {
  syncStateFromDom();
  if (_observer) return;
  try {
    _observer = new MutationObserver(syncStateFromDom);
    _observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    if (document.body) {
      _observer.observe(document.body, {
        attributes: true,
        attributeFilter: ["data-theme", "class"],
      });
    }
  } catch (_) {
    // MutationObserver 不可用时只做一次性同步，不报错。
  }
}

function applyToRoot(rootRef) {
  const el = rootRef?.value;
  if (!el || el.nodeType !== 1) return;
  el.setAttribute("data-csx-theme", _state.theme);
  if (_state.transparent) el.setAttribute("data-csx-transparent", "true");
  else el.removeAttribute("data-csx-transparent");
}

export function useCsxHostTheme(rootRef) {
  const isDark = computed(() => _state.theme === "dark");
  const isTransparent = computed(() => _state.transparent);
  const dialogContentClass = computed(() => {
    const classes = ["csx-dialog-overlay", _state.theme === "dark" ? "csx-mode-dark" : "csx-mode-light"];
    if (_state.transparent) classes.push("csx-mode-transparent");
    return classes.join(" ");
  });

  function sync() {
    syncStateFromDom();
    applyToRoot(rootRef);
  }

  onMounted(() => {
    ensureObserver();
    sync();
  });

  onUnmounted(() => {
    // 共享 observer 不随单个组件卸载断开：窗口、配置页与弹层共用，
    // 只要插件还在宿主里，主题变化就要继续同步。
  });

  return { syncCsxHostTheme: sync, isDark, isTransparent, dialogContentClass };
}
