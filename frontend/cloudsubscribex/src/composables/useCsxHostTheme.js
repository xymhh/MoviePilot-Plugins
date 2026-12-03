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
import { onMounted, onUnmounted } from "vue";

function readHostTheme() {
  try {
    return String(document?.documentElement?.dataset?.theme || "").toLowerCase();
  } catch (_) {
    return "";
  }
}

export function useCsxHostTheme(rootRef) {
  let observer = null;

  function sync() {
    const el = rootRef?.value;
    if (!el || el.nodeType !== 1) return;
    const theme = readHostTheme();
    el.setAttribute("data-csx-theme", theme === "dark" || theme === "purple" ? "dark" : "light");
    if (theme === "transparent") el.setAttribute("data-csx-transparent", "true");
    else el.removeAttribute("data-csx-transparent");
  }

  onMounted(() => {
    sync();
    try {
      observer = new MutationObserver(sync);
      observer.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["data-theme"],
      });
    } catch (_) {
      // MutationObserver 不可用时只做一次性同步，不报错。
    }
  });

  onUnmounted(() => {
    try {
      observer?.disconnect();
    } catch (_) {
      // ignore
    }
  });

  return { syncCsxHostTheme: sync };
}
