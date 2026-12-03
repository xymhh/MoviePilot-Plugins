// 3.8.3 行为测试：在 node 下用最小 DOM 桩执行真实的
// frontend/cloudsubscribex/src/composables/useCsxHostTheme.js，
// 模拟宿主主题信号变化，断言 token（data-csx-theme /
// data-csx-transparent / dialogContentClass）跟着切换。
//
// 桩：
// - document：documentElement/body 各带 className + getAttribute；
// - MutationObserver：记录 observe() 的 attributeFilter，可手动触发回调；
// - vuetify：经 loader.mjs 重定向到 vuetify-stub.mjs，useTheme() 返回
//   全局可控的假主题对象（或抛错，模拟无宿主 Vuetify 上下文）；
// - vue：经 loader.mjs 重定向到 vue-stub.mjs（CI 没有 node_modules，
//   真实解析会报 ERR_MODULE_NOT_FOUND）。桩只实现 composable 用到的
//   computed/reactive/onMounted/onUnmounted，computed 为惰性求值。
//
// 每个场景用带不同 ?s= 查询串的 URL 重新 import composable，拿到全新
// 的模块级单例状态（_state/_observer/_vuetifyTheme/_roots 互不干扰）。
//
// 用法：node tests/cs383_theme_harness/run.mjs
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
  // 真实 vue（runtime-dom）在 import 时就要 document.createElement，
  // 与主题逻辑无关，仅满足模块加载。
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
}

async function importFresh(scenario) {
  return import(`${COMPOSABLE}?s=${scenario}`);
}

// ---- 场景 1：Vuetify 主题对象是真信号；挂载后切主题要重写根属性 ----
async function scenarioVuetifyDrivesDark() {
  resetDom();
  globalThis.__csxVuetifyMode = "theme";
  globalThis.__csxFakeVuetifyTheme = {
    global: { current: { value: { dark: false } }, name: { value: "light" } },
  };
  htmlEl.className = "v-theme--light";
  const { useCsxHostTheme } = await importFresh("vuetify");
  const root = makeRoot();
  const { isDark, isTransparent, themeMode, dialogContentClass } = useCsxHostTheme(root);
  // themeMode 是 3.8.3 新增（与 115STRM 同名）；旧版没有，用可选链，
  // 让旧代码走到后面的暗色断言再失败，而不是在这里直接崩掉。
  const mode = () => themeMode?.value;
  check("s1: 浅色宿主初始为 light", isDark.value === false && mode() === "light");
  check(
    "s1: 浅色宿主根属性 data-csx-theme=light",
    root.value.getAttribute("data-csx-theme") === "light",
  );

  // 宿主切深色：只改 Vuetify 主题对象 + html 类（MP 不写 data-theme）。
  globalThis.__csxFakeVuetifyTheme.global.current.value.dark = true;
  globalThis.__csxFakeVuetifyTheme.global.name.value = "dark";
  htmlEl.className = "v-theme--dark";
  fireObservers();
  check("s1: Vuetify dark=true 后 isDark", isDark.value === true && mode() === "dark");
  check(
    "s1: 挂载后切主题重写根属性 data-csx-theme=dark（3.8.2 漏掉的一步）",
    root.value.getAttribute("data-csx-theme") === "dark",
    `实际=${root.value.getAttribute("data-csx-theme")}`,
  );
  check(
    "s1: 深色弹层类含 csx-mode-dark",
    dialogContentClass.value.includes("csx-dialog-overlay") &&
      dialogContentClass.value.includes("csx-mode-dark"),
    `实际=${dialogContentClass.value}`,
  );
  check("s1: 非透明", isTransparent.value === false);

  // observer 必须同时监听 html 的 class 与 style（只换 class 的切换）。
  const obs = globalThis.__csxObservers[0];
  const htmlObs = obs?.observations.find((o) => o.target === htmlEl);
  const bodyObs = obs?.observations.find((o) => o.target === bodyEl);
  check(
    "s1: observer 监听 html data-theme/class/style",
    Boolean(
      htmlObs &&
        htmlObs.options.attributeFilter.includes("data-theme") &&
        htmlObs.options.attributeFilter.includes("class") &&
        htmlObs.options.attributeFilter.includes("style"),
    ),
    JSON.stringify(htmlObs?.options),
  );
  check(
    "s1: observer 监听 body data-theme/class",
    Boolean(
      bodyObs &&
        bodyObs.options.attributeFilter.includes("data-theme") &&
        bodyObs.options.attributeFilter.includes("class"),
    ),
    JSON.stringify(bodyObs?.options),
  );
}

// ---- 场景 2：无 Vuetify 上下文时退回 DOM 信号（class 子串） ----------
async function scenarioDomClassFallback() {
  resetDom();
  globalThis.__csxVuetifyMode = "throw";
  const { useCsxHostTheme } = await importFresh("domclass");
  const root = makeRoot();
  const { isDark } = useCsxHostTheme(root);
  check("s2: 无 Vuetify、浅色类时为 light", isDark.value === false);

  // 宿主只换类：v-theme--dark（子串 theme--dark 命中）。
  htmlEl.className = "v-application v-theme--dark";
  fireObservers();
  check(
    "s2: html 类含 v-theme--dark 时为 dark",
    isDark.value === true,
    `isDark=${isDark.value}`,
  );
  check(
    "s2: 根属性跟随为 dark",
    root.value.getAttribute("data-csx-theme") === "dark",
    `实际=${root.value.getAttribute("data-csx-theme")}`,
  );

  htmlEl.className = "v-application v-theme--light";
  fireObservers();
  check("s2: 类切回 v-theme--light 时回到 light", isDark.value === false);
  check(
    "s2: 根属性跟随为 light",
    root.value.getAttribute("data-csx-theme") === "light",
    `实际=${root.value.getAttribute("data-csx-theme")}`,
  );
}

// ---- 场景 3：data-theme 信号（purple → dark；transparent） ----------
async function scenarioDataTheme() {
  resetDom();
  globalThis.__csxVuetifyMode = "throw";
  const { useCsxHostTheme } = await importFresh("datatheme");
  const root = makeRoot();
  const { isDark, isTransparent, dialogContentClass } = useCsxHostTheme(root);

  htmlEl.setAttribute("data-theme", "purple");
  fireObservers();
  check("s3: data-theme=purple 判 dark", isDark.value === true);

  htmlEl.setAttribute("data-theme", "transparent");
  fireObservers();
  check("s3: data-theme=transparent 时 transparent", isTransparent.value === true);
  check(
    "s3: 透明时根属性 data-csx-transparent=true",
    root.value.getAttribute("data-csx-transparent") === "true",
  );
  check(
    "s3: 透明弹层类含 csx-mode-transparent",
    dialogContentClass.value.includes("csx-mode-transparent"),
    `实际=${dialogContentClass.value}`,
  );

  htmlEl.setAttribute("data-theme", "light");
  fireObservers();
  check("s3: data-theme=light 回到 light 且不透明", isDark.value === false && isTransparent.value === false);
  check(
    "s3: 回浅色后 data-csx-transparent 已移除",
    root.value.getAttribute("data-csx-transparent") === null,
  );
}

await scenarioVuetifyDrivesDark();
await scenarioDomClassFallback();
await scenarioDataTheme();

console.warn = origWarn;
if (failures.length > 0) {
  console.log(`FAILURES: ${failures.length}`);
  process.exit(1);
}
console.log("ALL PASS");
