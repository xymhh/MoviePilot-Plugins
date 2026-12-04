// 3.8.5：主题信号改走 MP 官方插件前端 SDK v1 的 environment 能力——
// 3.8.2–3.8.4 全是反推宿主实现（MutationObserver 读 html[data-theme] →
// 猜 Vuetify useTheme() / v-theme--dark 类 → 自定义 .csx-scope token +
// data-csx-theme），Howard 指出走了歪路，官方文档才是正路。
//
// 官方契约（线上 v3.2.13 前端本身提供，已核实）：
// - https://mp.xymhh.eu.org/plugin-sdk/v1/index.d.ts（build:plugin-sdk
//   由 src/sdk/plugin.ts 生成）：PLUGIN_HOST_SDK_KEY = "moviepilot:sdk"；
//   PluginEnvironmentSnapshot { theme: 'light' | 'dark'; ... }；
//   PluginEnvironmentServices { getSnapshot(); subscribe(listener): () => void;
//   hasPermission(...) }；PluginHostSDK.environment? 可选；
//   supports(capability) 未知能力返回 false；PluginHostProps { hostSdk? }；
//   能力名 'environment' 在 Page/Config/Dashboard/AppPage 上都支持。
// - v3.2.13 源码（~/workspace/scratch/moviepilot-frontend，只读参考）：
//   src/composables/usePluginDataServices.ts:22,37,49-60：environment 就是
//   Vuetify useTheme().global.current.value.dark ? 'dark' : 'light'，
//   subscribe 立即回调一次 + deep watch，返回取消函数；
//   src/composables/usePluginHostSDK.ts:72 provide(PLUGIN_HOST_SDK_KEY, sdk)；
//   PluginDataDialog.vue / PluginConfigDialog.vue / pages/plugin/app.vue /
//   DashboardElement.vue 四处宿主入口都把 :host-sdk="hostSdk" 传给联邦远程组件。
// 结论：线上 v3.2.13 提供 SDK v1 + environment，不需要 fallback 当主路；
// 但 fallback 仍保留（旧宿主无 SDK 时才走旧路）。
//
// SDK 解析顺序：显式传入的 hostSdk 参数 → inject('moviepilot:sdk') → 无。
// 能力检测用 sdk.supports('environment') 且 sdk.environment 存在，两者
// 都满足才走 SDK 路。SDK 路：getSnapshot().theme 定初始档，
// subscribe(listener) 跟后续切换（立即回调一次，返回取消函数；模块级
// 单例只订阅一次，取消函数存好，宿主失效时宿主侧自动清理）。
// SDK 路上不调 Vuetify 的 useTheme()。
// Fallback（仅 SDK/environment 不可用时）：保留 3.8.3/3.8.4 的三路猜测
// 原样（Vuetify useTheme / html[data-theme] / v-theme--dark 类子串 +
// MutationObserver），不要删。fallback 的三重信号照抄 115STRM 的
// useThemeAdapter（同一台宿主上实测跟随主题正常，
// ~/workspace/ddsrem-plugins/frontend.v3/p115strmhelper/src/components/
// composables/useThemeAdapter.js，只读），优先级 ① > ② > ③；联邦共享的
// Vuetify 是单例（vite.config.js shared: vuetify { singleton: true,
// generate: false }，115STRM 同款配置），useTheme() 拿到的是宿主的主题
// 实例；调用包在 try/catch 里，无 Vuetify 上下文时退回 DOM 信号，不报错。
// 透明档：SDK 快照没有 transparent 概念；isTransparent /
// data-csx-transparent 继续用现有办法从 DOM 信号推导（仅作 adjunct，
// 默认 false），SDK 路上只读 DOM，不读 Vuetify 主题名。
// 对外 API：useCsxHostTheme(rootRef, hostSdk = null) → { syncCsxHostTheme,
// isDark, isTransparent, themeMode, dialogContentClass }；模块级 _roots
// 登记 + 每次同步重写 data-csx-theme / data-csx-transparent 的机制保留。
//
// 玻璃（3.8.5 评估结论：不改）：CSX 的手写 backdrop-filter:
// blur(var(--csx-blur-chrome))（22px）保持原样，不加
// data-glass-optical-surface。依据见 PR 正文：
// ① v3.2.13 useGlassOpticalRenderer.ts:470-472，isGlassOpticalElementEligible
//    要求 !element.closest('.v-overlay')，而 CSX 页挂在宿主插件弹窗
//    （.v-overlay__content，同一文件 :455 排除列表）里，
//    加了属性也会被排除；② dynamic 模式会叠加指针流场/局部折射/拖尾
//    （uniformDynamics=1，:2150），原型没有这些动态效果；③ 非玻璃主题
//    下属性无作用，手写 blur 才是全主题兜底。
//
// 约束不变：绝不重新引入 `html[...]` 开头的选择器（联邦 CSS 过滤会
// 删掉它们，3.8.0 dist 实测教训），继续用 .csx-scope[data-csx-theme
// ="dark"] 方案，由本 composable 把主题同步到 scope 根元素上。
// 状态与订阅仍是模块级单例：窗口、配置页与各弹层共用一份。
import { computed, inject, onMounted, onUnmounted, reactive } from "vue";
import { useTheme } from "vuetify";

// 共享主题状态：light/dark + 是否透明壁纸主题。
const _state = reactive({ theme: "light", transparent: false });
let _observer = null;
// 联邦共享的宿主 Vuetify 主题实例（单例；无上下文时为 null，走 DOM 信号）。
// 只在 fallback 路上使用：SDK 路上不调 useTheme()。
let _vuetifyTheme = null;
// 已挂 rootRef 的 scope 根元素（ref 对象本身；卸载时注销）。
const _roots = new Set();
// 官方 SDK 环境订阅（模块级单例）：只订阅一次，取消函数存好，
// 宿主失效时宿主侧自动清理。
let _sdk = null;
let _sdkUnsubscribe = null;
let _sdkActive = false;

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

function syncTransparentFromDom() {
  // SDK 快照没有 transparent 概念：透明只从 DOM 信号推导（adjunct，默认 false）。
  const { dataTheme, classStr } = readDomSignals();
  _state.transparent = dataTheme === "transparent" || classStr.includes("theme--transparent");
}

function syncStateFromSdk(sdk) {
  const snapshot = sdk?.environment?.getSnapshot?.();
  _state.theme = snapshot?.theme === "dark" ? "dark" : "light";
  // SDK 路上不读 Vuetify 主题名：透明只看 DOM 信号。
  syncTransparentFromDom();
  applyToAllRoots();
}

function sdkHasEnvironment(sdk) {
  if (!sdk || typeof sdk !== "object") return false;
  try {
    // 能力检测用 supports()：未知能力返回 false，不能按主程序版本猜测。
    if (typeof sdk.supports !== "function" || !sdk.supports("environment")) return false;
  } catch (_) {
    return false;
  }
  const env = sdk.environment;
  return !!env && typeof env.getSnapshot === "function" && typeof env.subscribe === "function";
}

function resolveHostSdk(explicitSdk) {
  if (explicitSdk && typeof explicitSdk === "object") return explicitSdk;
  try {
    // 宿主在应用级 provide(PLUGIN_HOST_SDK_KEY, sdk)，key 是 "moviepilot:sdk"。
    const injected = inject("moviepilot:sdk");
    if (injected && typeof injected === "object") return injected;
  } catch (_) {
    // 无注入上下文时 inject 抛错/告警：当作无 SDK，走 fallback。
  }
  return null;
}

function ensureSdkSubscription(sdk) {
  if (_sdkUnsubscribe) return true;
  try {
    const unsubscribe = sdk.environment.subscribe((snapshot) => {
      _state.theme = snapshot?.theme === "dark" ? "dark" : "light";
      syncTransparentFromDom();
      applyToAllRoots();
    });
    if (typeof unsubscribe === "function") _sdkUnsubscribe = unsubscribe;
    _sdk = sdk;
    _sdkActive = true;
    return true;
  } catch (_) {
    // subscribe 失败：当作无 SDK，走 fallback。
    _sdk = null;
    _sdkActive = false;
    return false;
  }
}

function syncStateFromDom() {
  // SDK 路接管后，旧路猜测不得再覆盖官方信号（observer 回调也会走到这里）。
  if (_sdkActive) return;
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

// 3.9.8：SDK environment → 原型变量映射。原型深色档在
// csx-prototype.css 里只挂在 `@media (prefers-color-scheme: dark)` 下，
// 与 SDK 的 theme 快照无关：宿主切深色但系统是浅色时，原型类
// （.window/.card/.btn/.badge/.banner 等用的 --bg/--card/--text…）
// 仍走浅色值——3.9.5“弹层开着切主题不原地变色”的同类问题。
// styles/* 不在本轮改动范围，改不了那条媒体查询；改由本 composable
// 在每次同步时把原型变量以内联样式写到每个已登记的 scope 根元素上
// （内联样式优先级高于样式表里的媒体查询，SDK 快照即唯一真相；
// light 档也显式写全 15 个量，SDK 说浅色时系统深色不再反向覆盖）。
// 色值一字不改照抄移植规格 §1.1（浅色）/ §1.2（深色）；其余 7 个
// 深色不变的变量（--blue/--blue-strong/--pink/--pink2/--green/
// --amber/--red）不写——样式表里的浅色定义继续生效。
// 注意：原型另有 6 处深色单点改色（.btn.danger/.badge.green/.amber/
// .red/.card-in 内顶光/.banner/.toast）是选择器内改色、不是变量，
// 内联变量覆盖不到它们——3.9.8 已在 csx-prototype.css 末尾追加
// .csx-scope[data-csx-theme="dark"] 覆盖区（值照抄原型深色值），
// 与本 composable 写到根元素的 data-csx-theme 同步，不再跟系统
// 媒体查询。applyToRoot() 在写内联变量的同一处给根元素设置
// data-csx-theme="light"/"dark"，light 时覆盖区选择器全不命中。
// 弹层开着切主题也能原地跟上：弹层根同样经 useCsxHostTheme 登记在
// _roots 里，applyToAllRoots() 在 SDK subscribe 回调里立即重写。
const PROTO_VARS_LIGHT = {
  "--ink-blue": "#0369a1",
  "--pink-ink": "#be185d",
  "--bg": "#f6f9fc",
  "--card": "#ffffff",
  "--text": "#0f172a",
  "--text2": "rgba(15,23,42,.62)",
  "--text3": "rgba(15,23,42,.42)",
  "--tray": "rgba(91,207,250,.07)",
  "--inset": "rgba(15,23,42,.045)",
  "--hair": "rgba(15,23,42,.09)",
  "--hair2": "rgba(15,23,42,.06)",
  "--card-shadow": "0 1px 2px rgba(15,23,42,.05),0 8px 24px -12px rgba(3,105,161,.18)",
  "--glass": "rgba(246,249,252,.72)",
  "--field-bg": "#ffffff",
  "--seg-bg": "rgba(15,23,42,.06)",
};
const PROTO_VARS_DARK = {
  "--ink-blue": "#7dd3fc",
  "--pink-ink": "#f9a8c9",
  "--bg": "#0b1220",
  "--card": "#16202f",
  "--text": "#f1f5f9",
  "--text2": "rgba(241,245,249,.66)",
  "--text3": "rgba(241,245,249,.44)",
  "--tray": "rgba(91,207,250,.08)",
  "--inset": "rgba(255,255,255,.06)",
  "--hair": "rgba(255,255,255,.12)",
  "--hair2": "rgba(255,255,255,.07)",
  "--card-shadow": "0 1px 2px rgba(0,0,0,.4),0 10px 26px -12px rgba(0,0,0,.6)",
  "--glass": "rgba(11,18,32,.66)",
  "--field-bg": "#0e1624",
  "--seg-bg": "rgba(255,255,255,.08)",
};

function applyToRoot(rootRef) {
  const el = rootRef?.value;
  if (!el || el.nodeType !== 1) return;
  el.setAttribute("data-csx-theme", _state.theme);
  if (_state.transparent) el.setAttribute("data-csx-transparent", "true");
  else el.removeAttribute("data-csx-transparent");
  // 3.9.8：SDK 主题 → 原型变量（见上方注释；light/dark 两档都显式写）。
  const vars = _state.theme === "dark" ? PROTO_VARS_DARK : PROTO_VARS_LIGHT;
  for (const [name, value] of Object.entries(vars)) {
    try {
      el.style.setProperty(name, value);
    } catch (_) {
      // 极少数宿主环境 style.setProperty 抛错时不阻断主题同步。
    }
  }
}

function applyToAllRoots() {
  for (const rootRef of _roots) applyToRoot(rootRef);
}

function ensureObserver() {
  // SDK 路接管后不建 observer：旧路猜测不得再驱动状态。
  if (_sdkActive) return;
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

export function useCsxHostTheme(rootRef, hostSdk = null) {
  // 先登记根：SDK 订阅的立即回调与 fallback 的首次同步都会立刻写属性，
  // 登记晚了初始档就写不到这个根上（3.8.5 harness s1/s5 反向验证过）。
  if (rootRef) _roots.add(rootRef);
  // 3.8.5：SDK 优先。显式 hostSdk 参数 → inject('moviepilot:sdk') → 无；
  // 能力检测用 supports('environment') 且 environment 存在，两者都满足
  // 才走 SDK 路；后挂载的入口解析到 SDK 时也可升级（单例只订阅一次）。
  const sdk = resolveHostSdk(hostSdk);
  if (sdk && sdkHasEnvironment(sdk)) {
    if (ensureSdkSubscription(sdk)) {
      // subscribe 按契约立即回调一次；再直读一次快照兜底非标准实现。
      try {
        syncStateFromSdk(sdk);
      } catch (_) {
        // 快照读失败也不报错：订阅回调已同步过一次。
      }
    }
  }
  // Fallback：仅当 SDK 路未接管时才建 Vuetify / observer。
  // 注意：useTheme() 调用只发生在这条分支里，SDK 路上绝不调 useTheme()。
  if (!_sdkActive) {
    // useTheme() 必须在 setup 上下文里调；无宿主 Vuetify 实例时抛错，
    // 兜底走 DOM 信号（与 115STRM 的 try/catch 同款）。
    if (!_vuetifyTheme) {
      try {
        _vuetifyTheme = useTheme();
      } catch (_) {
        _vuetifyTheme = null;
      }
    }
    // observer 在 setup 时就建好（幂等单例）：挂载前主题变化也不丢；
    // 根元素属性仍在 onMounted 后由 sync() 写（那时 ref 才有值）。
    if (typeof document !== "undefined") ensureObserver();
  }

  const isDark = computed(() => _state.theme === "dark");
  const isTransparent = computed(() => _state.transparent);
  const themeMode = computed(() => (_state.theme === "dark" ? "dark" : "light"));
  const dialogContentClass = computed(() => {
    const classes = ["csx-dialog-overlay", _state.theme === "dark" ? "csx-mode-dark" : "csx-mode-light"];
    if (_state.transparent) classes.push("csx-mode-transparent");
    return classes.join(" ");
  });

  function sync() {
    if (_sdkActive && _sdk) {
      try {
        syncStateFromSdk(_sdk);
      } catch (_) {
        // 快照读失败也不报错：上一次订阅回调的状态仍有效。
      }
    } else {
      syncStateFromDom();
    }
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
