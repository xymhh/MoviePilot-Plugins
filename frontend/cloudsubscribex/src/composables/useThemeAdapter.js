import {computed, onBeforeUnmount, onMounted, ref} from "vue";
import {useTheme} from "vuetify";

/**
 * CSX 宿主多主题自适应 Composable（仿 115STRM useThemeAdapter.js）。
 * 监听宿主 html[data-theme]（light/dark/purple/transparent 四态）+
 * Vuetify useTheme()，映射为 data-csx-theme="dark|light" 与
 * data-csx-transparent="true|false"：
 * - 写在 document.documentElement 上：teleport 到 body 的弹窗（设置页
 *   v-dialog、抽屉等）在 .csx-page-host 之外，也能吃到同一套变量；
 * - 同时写在插件根节点（.csx-page-host，传 rootRef 时）上，供壳内选择器用。
 * 只写属性、不动 Vuetify 主题本身；变量切换由 csx-theme.css 接管。
 * 输出无 `.v-` 前缀的属性与类名，避免被联邦构建的 PostCSS 插件剔除。
 */
export function useThemeAdapter(rootRef = null) {
  let vuetifyTheme = null;
  try {
    vuetifyTheme = useTheme();
  } catch {
    vuetifyTheme = null;
  }

  const domDark = ref(false);
  const domTransparent = ref(false);
  let observer = null;

  const applyThemeAttributes = () => {
    if (typeof document === "undefined") return;
    const theme = domDark.value ? "dark" : "light";
    const transparent = domTransparent.value ? "true" : "false";
    const html = document.documentElement;
    if (html) {
      html.setAttribute("data-csx-theme", theme);
      html.setAttribute("data-csx-transparent", transparent);
    }
    const root = rootRef?.value;
    if (root && typeof root.setAttribute === "function") {
      root.setAttribute("data-csx-theme", theme);
      root.setAttribute("data-csx-transparent", transparent);
    }
  };

  const syncFromDom = () => {
    if (typeof document === "undefined") return;
    const html = document.documentElement;
    const body = document.body;
    const dataTheme = (html?.getAttribute("data-theme") || body?.getAttribute("data-theme") || "").toLowerCase();
    const classStr = `${html?.className || ""} ${body?.className || ""}`.toLowerCase();

    domTransparent.value =
      dataTheme === "transparent" ||
      classStr.includes("theme--transparent");

    domDark.value =
      dataTheme === "dark" ||
      dataTheme === "purple" ||
      classStr.includes("theme--dark") ||
      classStr.includes("theme--purple");

    applyThemeAttributes();
  };

  onMounted(() => {
    syncFromDom();
    if (typeof MutationObserver !== "undefined" && typeof document !== "undefined") {
      observer = new MutationObserver(syncFromDom);
      observer.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["data-theme", "class", "style"],
      });
      if (document.body) {
        observer.observe(document.body, {
          attributes: true,
          attributeFilter: ["data-theme", "class"],
        });
      }
    }
  });

  onBeforeUnmount(() => {
    if (observer) {
      observer.disconnect();
      observer = null;
    }
  });

  const isDark = computed(() => {
    if (vuetifyTheme?.global?.current?.value) {
      if (vuetifyTheme.global.current.value.dark) return true;
    }
    return domDark.value;
  });

  const isTransparent = computed(() => {
    const name = String(vuetifyTheme?.global?.name?.value || "").toLowerCase();
    return domTransparent.value || name.includes("transparent");
  });

  const themeMode = computed(() => (isDark.value ? "dark" : "light"));

  return {
    isDark,
    isTransparent,
    themeMode,
  };
}
