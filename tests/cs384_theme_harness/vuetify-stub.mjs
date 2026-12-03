// 3.8.4 行为测试：Vuetify 桩。useTheme() 的返回值由全局开关控制，
// 模拟宿主主题对象（global.current.value.dark / global.name.value）。
// __csxVuetifyMode: "theme"（返回主题对象）| "throw"（模拟无宿主
// Vuetify 上下文，useTheme() 抛错，composable 应退回 DOM 信号）。
export function useTheme() {
  if (globalThis.__csxVuetifyMode === "throw") {
    throw new Error("No Vuetify instance");
  }
  return globalThis.__csxFakeVuetifyTheme;
}
