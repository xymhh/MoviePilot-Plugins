// 3.8.5 行为测试：在 node 下用最小 DOM 桩 + 桩 SDK 执行真实的
// frontend/cloudsubscribex/src/composables/useCsxHostTheme.js，
// 断言主题信号改走官方 SDK v1 environment 之后：
// - SDK 路：显式 hostSdk 参数或 inject('moviepilot:sdk') 解析出的 SDK，
//   且 supports('environment') 为真且 environment 存在时，
//   getSnapshot().theme 定初始档，subscribe(listener) 跟后续切换；
//   SDK 路上绝不调 Vuetify 的 useTheme()，不建 MutationObserver，
//   DOM 猜测信号不得覆盖 SDK；模块级单例只订阅一次；
// - Fallback：SDK 不可用（无 SDK / supports 为 false / 无 environment /
//   subscribe 抛错）时，3.8.3/3.8.4 的三路猜测原样工作；
// - 透明档：SDK 快照没有 transparent 概念，isTransparent 只从 DOM
//   信号推导，默认 false，SDK 路上不读 Vuetify 主题名。
//
// 桩（与 3.8.3/3.8.4 harness 同款做法，可在无 node_modules 的 CI 里跑）：
// - document：documentElement/body 各带 className + getAttribute；
// - MutationObserver：记录 observe() 的 attributeFilter，可手动触发回调；
// - vuetify：经 loader.mjs 重定向到 vuetify-stub.mjs，useTheme() 返回
//   全局可控的假主题对象（或抛错），调用次数记在 __csxUseThemeCalls；
// - vue：经 loader.mjs 重定向到 vue-stub.mjs（CI 没有 node_modules，
//   真实解析会报 ERR_MODULE_NOT_FOUND），inject 按全局开关
//   __csxInjectedSdk 返回注入的 SDK。
//
// 每个场景用带不同 ?s= 查询串的 URL 重新 import composable，拿到全新
// 的模块级单例状态（_state/_observer/_vuetifyTheme/_roots/_sdk 互不干扰）。
//
// 用法：node tests/cs385_theme_harness/run.mjs
// 成功打印 ALL PASS 并 exit 0；任一断言失败打印 FAIL 并 exit 1。
import { register } from "node:module";
import { pathToFileURL } from "node:url";
import { fileURLToPath } from "node:url";
import path from "node:path";

register("./loader.mjs", import.meta.url);

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const COMPOSABLE = pathToFileURL(
  path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src", "composables", "useCsxHostTheme.js"),
).href;

const failures = [];
function check(name, cond, detail = "") {
  if (cond) {
    console.log(`PASS ${name}`);
  } else {
    failures.push(name);
    console.log(`FAIL ${name}${detail ? ` — ${detail}` : ""}`);
  }
}

// ---- 最小 DOM 桩 -------------------------------------------------------
function makeEl() {
  const attrs = new Map();
  return {
    nodeType: 1,
    className: "",
    getAttribute(name) {
      return attrs.has(name) ? attrs.get(name) : null;
    },
    setAttribute(name, value) {
      attrs.set(name, String(value));
    },
    removeAttribute(name) {
      attrs.delete(name);
    },
    hasAttribute(name) {
      return attrs.has(name);
    },
    _attrs: attrs,
  };
}

const htmlEl = makeEl();
const bodyEl = makeEl();
globalThis.document = {
  documentElement: htmlEl,
  body: bodyEl,
  createElement() {
    return { content: {}, innerHTML: "" };
  },
};

globalThis.__csxObservers = [];
globalThis.MutationObserver = class {
  constructor(cb) {
    this.cb = cb;
    this.observations = [];
    globalThis.__csxObservers.push(this);
  }
  observe(target, options) {
    this.observations.push({ target, options });
  }
  disconnect() {}
};
function fireObservers() {
  for (const o of globalThis.__csxObservers) o.cb();
}

function makeRoot() {
  return { value: makeEl() };
}

// Vue 在无组件实例时调 onMounted/onUnmounted 只告警；测试期间屏蔽。
const origWarn = console.warn;
console.warn = () => {};

function resetDom() {
  htmlEl.className = "";
  bodyEl.className = "";
  for (const el of [htmlEl, bodyEl]) {
    for (const k of [...el._attrs.keys()]) el.removeAttribute(k);
  }
  globalThis.__csxObservers.length = 0;
  globalThis.__csxInjectedSdk = undefined;
  globalThis.__csxUseThemeCalls = 0;
}

async function importFresh(scenario) {
  return import(`${COMPOSABLE}?s=${scenario}`);
}

// ---- 桩 SDK ------------------------------------------------------------
// 按官方契约（plugin-sdk/v1/index.d.ts）造：supports(capability) /
// environment.getSnapshot() / environment.subscribe(listener) 立即回调
// 一次并返回取消函数。选项可模拟各种残缺宿主。
function makeSdk(initialTheme, options = {}) {
  const {
    supportsEnvironment = true,
    hasEnvironment = true,
    throwOnSubscribe = false,
    immediateCallback = true,
  } = options;
  let theme = initialTheme;
  const listeners = new Set();
  const calls = { supports: 0, getSnapshot: 0, subscribe: 0 };
  const sdk = {
    calls,
    supports(cap) {
      calls.supports += 1;
      return cap === "environment" ? supportsEnvironment : false;
    },
    // 宿主切主题：按契约通知全部订阅者。
    setTheme(next) {
      theme = next;
      for (const listener of [...listeners]) listener({ theme });
    },
    // 不通知订阅者：只改快照值，用来测手动 syncCsxHostTheme() 的重读。
    setThemeSilent(next) {
      theme = next;
    },
  };
  if (hasEnvironment) {
    sdk.environment = {
      getSnapshot() {
        calls.getSnapshot += 1;
        return { theme };
      },
      subscribe(listener) {
        calls.subscribe += 1;
        if (throwOnSubscribe) throw new Error("subscribe failed");
        listeners.add(listener);
        if (immediateCallback) listener({ theme });
        return () => listeners.delete(listener);
      },
    };
  }
  return sdk;
}

function setVuetifyFake(dark, name) {
  globalThis.__csxVuetifyMode = "theme";
  globalThis.__csxFakeVuetifyTheme = {
    global: { current: { value: { dark } }, name: { value: name } },
  };
}

// ---- 场景 1：显式 hostSdk，dark 快照定初始档，切换跟 subscribe 走 ----
async function scenarioExplicitSdk() {
  resetDom();
  // DOM 与 Vuetify 都说 light：SDK 必须赢，根仍为 dark。
  htmlEl.className = "v-theme--light";
  setVuetifyFake(false, "light");
  const sdk = makeSdk("dark");
  const { useCsxHostTheme } = await importFresh("explicit-sdk");
  const root = makeRoot();
  const { dialogContentClass } = useCsxHostTheme(root, sdk);

  check("s1: 显式 SDK dark 快照下根为 dark", root.value.getAttribute("data-csx-theme") === "dark",
    `实际=${root.value.getAttribute("data-csx-theme")}`);
  check("s1: 显式 SDK dark 下 dialogContentClass 为 dark",
    dialogContentClass.value.includes("csx-mode-dark"), `实际=${dialogContentClass.value}`);
  check("s1: SDK 路上不调 useTheme()", globalThis.__csxUseThemeCalls === 0,
    `实际调用 ${globalThis.__csxUseThemeCalls} 次`);
  check("s1: SDK 路上不建 MutationObserver", globalThis.__csxObservers.length === 0,
    `实际 ${globalThis.__csxObservers.length} 个`);
  check("s1: subscribe 只订阅一次", sdk.calls.subscribe === 1, `实际=${sdk.calls.subscribe}`);
  check("s1: 能力检测调过 supports(environment)", sdk.calls.supports >= 1);

  // 宿主切浅色：subscribe 监听器应把根带到 light。
  sdk.setTheme("light");
  check("s1: 宿主切 light 后根跟到 light", root.value.getAttribute("data-csx-theme") === "light",
    `实际=${root.value.getAttribute("data-csx-theme")}`);
  check("s1: 切 light 后 dialogContentClass 为 light",
    dialogContentClass.value.includes("csx-mode-light"), `实际=${dialogContentClass.value}`);

  // 切回深色：根跟回 dark。
  sdk.setTheme("dark");
  check("s1: 宿主切回 dark 后根跟回 dark", root.value.getAttribute("data-csx-theme") === "dark");

  // 第二个组件挂同一个 SDK：单例不得重复订阅。
  const root2 = makeRoot();
  useCsxHostTheme(root2, sdk);
  check("s1: 第二个组件不重复订阅", sdk.calls.subscribe === 1, `实际=${sdk.calls.subscribe}`);
  check("s1: 第二个根同样拿到 dark", root2.value.getAttribute("data-csx-theme") === "dark");

  // DOM 猜测信号事后变 dark 也不得干扰 SDK（无 observer，fireObservers 应无影响）。
  htmlEl.className = "v-theme--dark";
  fireObservers();
  check("s1: DOM 信号变化不干扰 SDK 态", root.value.getAttribute("data-csx-theme") === "dark");

  // 手动 sync：快照被静默改成 light，syncCsxHostTheme 应重读快照。
  const { syncCsxHostTheme } = useCsxHostTheme(root, sdk);
  sdk.setThemeSilent("light");
  syncCsxHostTheme();
  check("s1: 手动 sync 重读快照到 light", root.value.getAttribute("data-csx-theme") === "light",
    `实际=${root.value.getAttribute("data-csx-theme")}`);
}

// ---- 场景 2：SDK 只靠 inject('moviepilot:sdk') 也能解析 --------------
async function scenarioInjectedSdk() {
  resetDom();
  htmlEl.className = "v-theme--light";
  setVuetifyFake(false, "light");
  const sdk = makeSdk("dark");
  globalThis.__csxInjectedSdk = sdk;
  const { useCsxHostTheme } = await importFresh("injected-sdk");
  const root = makeRoot();
  useCsxHostTheme(root);

  check("s2: inject 的 SDK dark 下根为 dark", root.value.getAttribute("data-csx-theme") === "dark",
    `实际=${root.value.getAttribute("data-csx-theme")}`);
  check("s2: inject 路上不调 useTheme()", globalThis.__csxUseThemeCalls === 0,
    `实际调用 ${globalThis.__csxUseThemeCalls} 次`);
  sdk.setTheme("light");
  check("s2: inject 的 SDK 切 light 后根跟到 light",
    root.value.getAttribute("data-csx-theme") === "light");
}

// ---- 场景 3：supports('environment') 为 false → 回落旧路 ------------
async function scenarioSupportsFalse() {
  resetDom();
  setVuetifyFake(true, "dark");
  htmlEl.className = "v-theme--dark";
  const sdk = makeSdk("light", { supportsEnvironment: false });
  const { useCsxHostTheme } = await importFresh("supports-false");
  const root = makeRoot();
  useCsxHostTheme(root, sdk);

  check("s3: supports 为 false 时不订阅 SDK", sdk.calls.subscribe === 0);
  check("s3: supports 为 false 时回落 Vuetify dark，根为 dark",
    root.value.getAttribute("data-csx-theme") === "dark",
    `实际=${root.value.getAttribute("data-csx-theme")}`);
  check("s3: 回落旧路建了 observer", globalThis.__csxObservers.length > 0);
}

// ---- 场景 4：supports 为真但 environment 缺失 → 回落旧路 -------------
async function scenarioNoEnvironment() {
  resetDom();
  setVuetifyFake(true, "dark");
  const sdk = makeSdk("light", { hasEnvironment: false });
  const { useCsxHostTheme } = await importFresh("no-environment");
  const root = makeRoot();
  useCsxHostTheme(root, sdk);

  check("s4: environment 缺失时回落 Vuetify dark，根为 dark",
    root.value.getAttribute("data-csx-theme") === "dark",
    `实际=${root.value.getAttribute("data-csx-theme")}`);
}

// ---- 场景 5：完全无 SDK → 回落旧路（三路猜测原样） -------------------
async function scenarioNoSdkFallback() {
  resetDom();
  setVuetifyFake(true, "dark");
  htmlEl.className = "v-theme--dark";
  const { useCsxHostTheme } = await importFresh("no-sdk");
  const root = makeRoot();
  useCsxHostTheme(root);
  check("s5: 无 SDK 时回落 Vuetify dark，根为 dark",
    root.value.getAttribute("data-csx-theme") === "dark",
    `实际=${root.value.getAttribute("data-csx-theme")}`);

  // 只换 html 类（无 Vuetify 上下文）也能让根变 dark：旧路未删。
  resetDom();
  globalThis.__csxVuetifyMode = "throw";
  const mod2 = await importFresh("no-sdk-domclass");
  const root2 = makeRoot();
  mod2.useCsxHostTheme(root2);
  check("s5: 无 SDK、无 Vuetify、浅色类时根为 light",
    root2.value.getAttribute("data-csx-theme") === "light");
  htmlEl.className = "v-application v-theme--dark";
  fireObservers();
  check("s5: 无 SDK 时 html 类含 v-theme--dark，根为 dark",
    root2.value.getAttribute("data-csx-theme") === "dark",
    `实际=${root2.value.getAttribute("data-csx-theme")}`);
}

// ---- 场景 6：subscribe 抛错 → 回落旧路 -------------------------------
async function scenarioSubscribeThrows() {
  resetDom();
  setVuetifyFake(true, "dark");
  const sdk = makeSdk("light", { throwOnSubscribe: true });
  const { useCsxHostTheme } = await importFresh("subscribe-throws");
  const root = makeRoot();
  useCsxHostTheme(root, sdk);
  check("s6: subscribe 抛错时回落 Vuetify dark，根为 dark",
    root.value.getAttribute("data-csx-theme") === "dark",
    `实际=${root.value.getAttribute("data-csx-theme")}`);
  check("s6: subscribe 抛错后建了 observer（旧路接管）", globalThis.__csxObservers.length > 0);
}

// ---- 场景 7：透明档只从 DOM 推导，SDK 路上不读 Vuetify 主题名 -------
async function scenarioTransparentSdkPath() {
  resetDom();
  // Vuetify 主题名是 transparent，但 SDK 路上绝不能读它。
  setVuetifyFake(true, "transparent");
  const sdk = makeSdk("dark");
  const { useCsxHostTheme } = await importFresh("transparent-sdk");
  const root = makeRoot();
  const { isTransparent } = useCsxHostTheme(root, sdk);
  check("s7: SDK 路上 Vuetify 主题名 transparent 不得判定透明",
    root.value.hasAttribute("data-csx-transparent") === false &&
      isTransparent.value === false,
    `transparent=${isTransparent.value}`);
  check("s7: 透明判定不走 useTheme()", globalThis.__csxUseThemeCalls === 0);

  // DOM 类含 theme--transparent 时才判定透明。
  htmlEl.className = "v-theme--dark theme--transparent";
  sdk.setTheme("dark");
  check("s7: DOM 类含 theme--transparent 时判定透明",
    root.value.hasAttribute("data-csx-transparent") === true &&
      isTransparent.value === true,
    `transparent=${isTransparent.value}`);
  htmlEl.className = "v-theme--dark";
  sdk.setTheme("light");
  check("s7: DOM 透明信号消失后透明判定回到 false",
    root.value.hasAttribute("data-csx-transparent") === false &&
      isTransparent.value === false);
}

// ---- 场景 8：快照 theme 非 dark 一律按 light；subscribe 不立即回调时
// 靠 getSnapshot 重读兜底 ----------------------------------------------
async function scenarioSnapshotEdgeCases() {
  resetDom();
  setVuetifyFake(false, "light");
  const sdk = makeSdk("purple");
  const { useCsxHostTheme } = await importFresh("snapshot-edge");
  const root = makeRoot();
  useCsxHostTheme(root, sdk);
  check("s8: 快照 theme 非 dark 按 light 处理",
    root.value.getAttribute("data-csx-theme") === "light",
    `实际=${root.value.getAttribute("data-csx-theme")}`);

  resetDom();
  const lazySdk = makeSdk("dark", { immediateCallback: false });
  const mod2 = await importFresh("snapshot-lazy-subscribe");
  const root2 = makeRoot();
  mod2.useCsxHostTheme(root2, lazySdk);
  check("s8: subscribe 不立即回调时仍靠 getSnapshot 拿到 dark",
    root2.value.getAttribute("data-csx-theme") === "dark",
    `实际=${root2.value.getAttribute("data-csx-theme")}`);
}

await scenarioExplicitSdk();
await scenarioInjectedSdk();
await scenarioSupportsFalse();
await scenarioNoEnvironment();
await scenarioNoSdkFallback();
await scenarioSubscribeThrows();
await scenarioTransparentSdkPath();
await scenarioSnapshotEdgeCases();

console.warn = origWarn;
if (failures.length > 0) {
  console.log(`FAILURES: ${failures.length}`);
  process.exit(1);
}
console.log("ALL PASS");
