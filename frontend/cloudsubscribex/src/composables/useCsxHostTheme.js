// 3.8.3：宿主深色主题同步修复——只修深色同步失效，不碰 Dock。
//
// 根因（3.8.2 真机验证：MP 切深色后宿主侧栏变深，插件卡片仍是白色/浅色，
// 暗色 token  surface 22,32,47 / 文字 241,245,249 全未生效）：
// 3.8.2 的同步只认一个信号——document.documentElement/body 的
// dataset.theme（html[data-theme] / body[data-theme]），但 MP 根本不写
// data-theme：MP 核心 clone（jxxghp/MoviePilot，HEAD 0caa7fc）是纯后端
// Python 仓库，app/ 下 grep "theme" 只有 Vuetify 渲染模式等零星提及，
// 全仓无 data-theme、无 v-theme--dark、无主题名存储——html[data-theme]
// 从头到尾是个未经证实的假设。MP 前端是 Vuetify 3：主题切换时 Vuetify
// 改的是主题对象（useTheme().global.current.value.dark / .name）并在
// html/body 上挂 v-theme--dark 类（类名含子串 theme--dark），而不是写
// data-theme。3.8.2 的 syncStateFromDom 读不到 dataset.theme 就永远
// 返回 "" → theme 恒为 "light"，这就是深色宿主下插件恒浅色的直接原因。
//
// 权威参考：115STRM 的 useThemeAdapter（同一台宿主上实测跟随主题正常，
// ~/workspace/ddsrem-plugins/frontend.v3/p115strmhelper/src/components/
// composables/useThemeAdapter.js，只读），读三重信号：
//   ① Vuetify useTheme()：global.current.value.dark、global.name.value；
//   ② DOM：html/body 的 data-theme 属性；
//   ③ DOM：html/body className 含 theme--dark / theme--purple /
//      theme--transparent（子串匹配，Vuetify 3 的 v-theme--dark 命中）。
// 本模块照抄这三重信号，优先级 ① > ② > ③。联邦共享的 Vuetify 是
// 单例（vite.config.js shared: vuetify { singleton: true, generate:
// false }，115STRM 同款配置），useTheme() 拿到的是宿主的主题实例；
// 调用包在 try/catch 里，无 Vuetify 上下文时退回 DOM 信号，不报错。
//
// 3.8.2 的第二个 bug（同一次真机验证里被第一个 bug 盖住）：observer
// 回调只更新响应式 _state，从不把 data-csx-theme 重新写到已挂载的
// scope 根元素上——applyToRoot 只在 onMounted 的 sync() 里跑一次。
// 即使信号读对了，挂载后切主题也不会重绘卡片（只有弹层靠 computed 的
// dialogContentClass 能实时换肤）。修法：登记所有挂了 rootRef 的根
// 元素（模块级 _roots），每次同步后全部重写一遍属性；卸载时注销。
//
// observer 同样照抄 115STRM：html 监听 data-theme/class/style，body
// 监听 data-theme/class——主题切换可能只换 class（Vuetify 3 就是只换
// v-theme--dark 类），3.8.2 只监听 data-theme（+ body 的 class）必然
// 漏掉这种切换。
//
// 约束不变：绝不重新引入 `html[...]` 开头的选择器（联邦 CSS 过滤会
// 删掉它们，3.8.0 dist 实测教训），继续用 .csx-scope[data-csx-theme
// ="dark"] 方案，由本 composable 把主题同步到 scope 根元素上。
// 对外 API 不变：useCsxHostTheme(rootRef) → { syncCsxHostTheme,
// isDark, isTransparent, dialogContentClass }；另加 themeMode（与
// 115STRM 同名，'dark' | 'light'），只增不改。状态与 MutationObserver
// 仍是模块级单例：窗口、配置页与各弹层共用一份。
import { computed, onMounted, onUnmounted, reactive } from "vue";
import { useTheme } from "vuetify";

// 共享主题状态：light/dark + 是否透明壁纸主题。
const _state = reactive({ theme: "light", transparent: false });
let _observer = null;
// 联邦共享的宿主 Vuetify 主题实例（单例；无上下文时为 null，走 DOM 信号）。
let _vuetifyTheme = null;
// 已挂 rootRef 的 scope 根元素（ref 对象本身；卸载时注销）。
const _roots = new Set();

function readDomSignals() {
  if (typeof document === "undefined") return { dataTheme: "", classStr: "" };
  try {
    const html = document.documentElement;
    const body = document.body;
    const dataTheme = String(
      html?.getAttribute?.("data-theme") || body?.getAttribute?.("data-theme") || "",
    ).toLowerCase();
    const classStr = `${html?.className || ""} ${body?.className || ""}`.toLowerCase();
    return { dataTheme, classStr };
  } catch (_) {
    return { dataTheme: "", classStr: "" };
  }
}

function syncStateFromDom() {
  if (typeof document === "undefined") return;
  const { dataTheme, classStr } = readDomSignals();
  // ① Vuetify 主题对象是真信号：有实例时直接信它（与 115STRM 同款判定）。
  const current = _vuetifyTheme?.global?.current?.value;
  if (current) {
    _state.theme = current.dark ? "dark" : "light";
  } else {
    // ② DOM data-theme → ③ class 子串（含 Vuetify 3 的 v-theme--dark）。
    _state.theme =
      dataTheme === "dark" ||
      dataTheme === "purple" ||
      classStr.includes("theme--dark") ||
      classStr.includes("theme--purple")
        ? "dark"
        : "light";
  }
  // 透明：Vuetify 主题名含 transparent，或 DOM 两路信号任一命中。
  const themeName = String(_vuetifyTheme?.global?.name?.value || "").toLowerCase();
  _state.transparent =
    themeName.includes("transparent") ||
    dataTheme === "transparent" ||
    classStr.includes("theme--transparent");
  // 3.8.2 漏掉的一步：状态变了就要把属性重写到所有已挂载的根元素上，
  // 否则挂载后切主题只改 _state 不改 DOM，卡片永远不重绘。
  applyToAllRoots();
}

function applyToRoot(rootRef) {
  const el = rootRef?.value;
  if (!el || el.nodeType !== 1) return;
  el.setAttribute("data-csx-theme", _state.theme);
  if (_state.transparent) el.setAttribute("data-csx-transparent", "true");
  else el.removeAttribute("data-csx-transparent");
}

function applyToAllRoots() {
  for (const rootRef of _roots) applyToRoot(rootRef);
}

function ensureObserver() {
  syncStateFromDom();
  if (_observer) return;
  try {
    _observer = new MutationObserver(syncStateFromDom);
    _observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme", "class", "style"],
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

export function useCsxHostTheme(rootRef) {
  // useTheme() 必须在 setup 上下文里调；无宿主 Vuetify 实例时抛错，
  // 兜底走 DOM 信号（与 115STRM 的 try/catch 同款）。
  if (!_vuetifyTheme) {
    try {
      _vuetifyTheme = useTheme();
    } catch (_) {
      _vuetifyTheme = null;
    }
  }
  if (rootRef) _roots.add(rootRef);
  // observer 在 setup 时就建好（幂等单例）：挂载前主题变化也不丢；
  // 根元素属性仍在 onMounted 后由 sync() 写（那时 ref 才有值）。
  if (typeof document !== "undefined") ensureObserver();

  const isDark = computed(() => _state.theme === "dark");
  const isTransparent = computed(() => _state.transparent);
  const themeMode = computed(() => (_state.theme === "dark" ? "dark" : "light"));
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
    // 只注销本组件的根元素；共享 observer 不随单个组件卸载断开：
    // 窗口、配置页与弹层共用，只要插件还在宿主里，主题变化就要继续同步。
    if (rootRef) _roots.delete(rootRef);
  });

  return { syncCsxHostTheme: sync, isDark, isTransparent, themeMode, dialogContentClass };
}
