// 3.8.4 行为测试：在 node 下用最小 DOM 桩执行真实的
// frontend/cloudsubscribex/src/composables/useCsxHostTheme.js，
// 模拟 3.8.4 修的四个嵌套 scope 根（DashboardPage /
// OrganizeWorkbench / SearchChannelsPage / DownloadTransferPage，
// 各挂自己的 ref 并调 useCsxHostTheme(ref)），断言宿主深色时四个根
// 都拿到 data-csx-theme="dark"；再按 csx-theme.css 的规则算一次
// token：带 data-csx-theme="dark" 的根下 --csx-bg-card 解析为暗色
// #16202f、--csx-text-primary 为 #f1f5f9，浅色宿主下仍为 #ffffff /
// #0f172a。
//
// 桩（与 3.8.3 harness 同款）：
// - document：documentElement/body 各带 className + getAttribute；
// - MutationObserver：记录 observe() 的 attributeFilter，可手动触发回调；
// - vuetify：经 loader.mjs 重定向到 vuetify-stub.mjs，useTheme() 返回
//   全局可控的假主题对象（或抛错，模拟无宿主 Vuetify 上下文）；
// - vue：经 loader.mjs 重定向到 vue-stub.mjs（CI 没有 node_modules，
//   真实解析会报 ERR_MODULE_NOT_FOUND）。
//
// 每个场景用带不同 ?s= 查询串的 URL 重新 import composable，拿到全新
// 的模块级单例状态（_state/_observer/_vuetifyTheme/_roots 互不干扰）。
//
// 用法：node tests/cs384_theme_harness/run.mjs
// 成功打印 ALL PASS 并 exit 0；任一断言失败打印 FAIL 并 exit 1。
import { register } from "node:module";
import { pathToFileURL } from "node:url";
import { fileURLToPath } from "node:url";
import path from "node:path";
import fs from "node:fs";

register("./loader.mjs", import.meta.url);

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const COMPOSABLE = pathToFileURL(
  path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src", "composables", "useCsxHostTheme.js"),
).href;
const THEME_CSS = path.join(
  REPO_ROOT,
  "frontend",
  "cloudsubscribex",
  "src",
  "styles",
  "csx-theme.css",
);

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

// Vue ref 的结构就是 { value: el }；四个修复文件在 setup 里做的正是
// `const <name>Ref = ref(null); useCsxHostTheme(<name>Ref)`，根挂载后
// ref.value 就是根元素。这里直接以挂载后的状态注册四个根。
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

// ---- token 解析 ---------------------------------------------------------
// CSS 变量是继承型：卡片表面由 background: var(--csx-bg-card) 绘制。
// 同一元素上浅色 `.csx-scope` 与暗色 `.csx-scope[data-csx-theme="dark"]`
// 都声明了 --csx-bg-card，暗色规则特异度更高（类 + 属性 > 仅类），
// 所以根一旦带上 data-csx-theme="dark"，该根及子孙卡片解析到的就是
// 暗色值；无属性时只有浅色规则生效。按这条规则算有效 token。
function parseTokenBlock(css, selectorStart) {
  const start = css.indexOf(selectorStart);
  if (start < 0) return null;
  const open = css.indexOf("{", start);
  const close = css.indexOf("}", open);
  if (open < 0 || close < 0) return null;
  const body = css.slice(open + 1, close);
  const get = (name) => {
    const m = body.match(new RegExp(`${name}\\s*:\\s*([^;]+);`));
    return m ? m[1].trim() : null;
  };
  return { bgCard: get("--csx-bg-card"), textPrimary: get("--csx-text-primary") };
}

function effectiveTokens(theme) {
  const css = fs.readFileSync(THEME_CSS, "utf-8");
  const light = parseTokenBlock(css, ".csx-scope,\n.csx-dialog-overlay {");
  const dark = parseTokenBlock(css, '.csx-scope[data-csx-theme="dark"]');
  if (!light || !dark) return null;
  // 暗色根：暗色规则胜出；浅色根：只有浅色规则生效。
  return theme === "dark" ? dark : light;
}

// ---- 场景 1：四个嵌套根，深色宿主（Vuetify 信号）下全变 dark ---------
async function scenarioFourNestedRootsDark() {
  resetDom();
  globalThis.__csxVuetifyMode = "theme";
  globalThis.__csxFakeVuetifyTheme = {
    global: { current: { value: { dark: false } }, name: { value: "light" } },
  };
  htmlEl.className = "v-theme--light";
  const { useCsxHostTheme } = await importFresh("four-roots");
  // 四个修复文件的根 ref（与源码里的 ref 名一一对应）。
  const roots = {
    dashboardScopeRef: makeRoot(),
    organizeScopeRef: makeRoot(),
    searchChannelsScopeRef: makeRoot(),
    downloadTransferScopeRef: makeRoot(),
  };
  for (const root of Object.values(roots)) useCsxHostTheme(root);

  const allLight = Object.values(roots).every(
    (r) => r.value.getAttribute("data-csx-theme") === "light",
  );
  check("s1: 浅色宿主下四个嵌套根初始均为 light", allLight);

  // 宿主切深色：只改 Vuetify 主题对象 + html 类（MP 不写 data-theme）。
  globalThis.__csxFakeVuetifyTheme.global.current.value.dark = true;
  globalThis.__csxFakeVuetifyTheme.global.name.value = "dark";
  htmlEl.className = "v-theme--dark";
  fireObservers();
  for (const [name, root] of Object.entries(roots)) {
    check(
      `s1: 深色宿主下 ${name} 得 data-csx-theme=dark（3.8.3 旧版恒为 light）`,
      root.value.getAttribute("data-csx-theme") === "dark",
      `实际=${root.value.getAttribute("data-csx-theme")}`,
    );
  }

  // 切回浅色：四个根应一起回到 light（单例多根共用，无冲突）。
  globalThis.__csxFakeVuetifyTheme.global.current.value.dark = false;
  globalThis.__csxFakeVuetifyTheme.global.name.value = "light";
  htmlEl.className = "v-theme--light";
  fireObservers();
  const allBack = Object.values(roots).every(
    (r) => r.value.getAttribute("data-csx-theme") === "light",
  );
  check("s1: 切回浅色后四个根一起回到 light", allBack);
}

// ---- 场景 2：无 Vuetify 上下文，只换 html 类也能让嵌套根变 dark ------
async function scenarioFourNestedRootsDomClass() {
  resetDom();
  globalThis.__csxVuetifyMode = "throw";
  const { useCsxHostTheme } = await importFresh("four-roots-domclass");
  const root = makeRoot();
  useCsxHostTheme(root);
  check("s2: 无 Vuetify、浅色类时嵌套根为 light", root.value.getAttribute("data-csx-theme") === "light");

  htmlEl.className = "v-application v-theme--dark";
  fireObservers();
  check(
    "s2: html 类含 v-theme--dark 时嵌套根为 dark",
    root.value.getAttribute("data-csx-theme") === "dark",
    `实际=${root.value.getAttribute("data-csx-theme")}`,
  );
}

// ---- 场景 3：token 解析——暗色根下卡片表面与文字确为暗色值 ----------
function scenarioTokenResolution() {
  const dark = effectiveTokens("dark");
  check("s3: 暗色规则存在且可解析", dark !== null);
  if (dark) {
    check("s3: 暗色根下 --csx-bg-card 解析为 #16202f", dark.bgCard === "#16202f", `实际=${dark.bgCard}`);
    check(
      "s3: 暗色根下 --csx-text-primary 解析为 #f1f5f9",
      dark.textPrimary === "#f1f5f9",
      `实际=${dark.textPrimary}`,
    );
  }
  const light = effectiveTokens("light");
  check("s3: 浅色规则存在且可解析", light !== null);
  if (light) {
    check("s3: 浅色根下 --csx-bg-card 仍为 #ffffff", light.bgCard === "#ffffff", `实际=${light.bgCard}`);
    check(
      "s3: 浅色根下 --csx-text-primary 仍为 #0f172a",
      light.textPrimary === "#0f172a",
      `实际=${light.textPrimary}`,
    );
  }
  const css = fs.readFileSync(THEME_CSS, "utf-8");
  check(
    "s3: 卡片表面确由 var(--csx-bg-card) 绘制",
    css.includes("background: var(--csx-bg-card)"),
  );
}

await scenarioFourNestedRootsDark();
await scenarioFourNestedRootsDomClass();
scenarioTokenResolution();

console.warn = origWarn;
if (failures.length > 0) {
  console.log(`FAILURES: ${failures.length}`);
  process.exit(1);
}
console.log("ALL PASS");
