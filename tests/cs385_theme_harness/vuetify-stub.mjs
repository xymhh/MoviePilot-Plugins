// 3.8.5 行为测试：Vuetify 桩（与 3.8.4 harness 同款，另计调用次数）。
// useTheme() 的返回值由全局开关控制，模拟宿主主题对象
// （global.current.value.dark / global.name.value）。
// __csxVuetifyMode: "theme"（返回主题对象）| "throw"（模拟无宿主
// Vuetify 上下文，useTheme() 抛错，composable 应退回 DOM 信号）。
// 每次调用记一次数：SDK 路上 composable 绝不调 useTheme()，
// __csxUseThemeCalls 在 SDK 场景里必须保持为 0。
export function useTheme() {
  globalThis.__csxUseThemeCalls = (globalThis.__csxUseThemeCalls || 0) + 1;
  if (globalThis.__csxVuetifyMode === "throw") {
    throw new Error("No Vuetify instance");
  }
  return globalThis.__csxFakeVuetifyTheme;
}
