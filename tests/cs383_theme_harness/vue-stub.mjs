// 3.8.3 行为测试：Vue 最小桩。
//
// CI 环境没有 node_modules（不跑 pnpm install），真实 composable 的
// `import ... from "vue"` 在 CI 里解析失败（ERR_MODULE_NOT_FOUND），
// 所以 "vue" 也要像 "vuetify" 一样经 loader.mjs 重定向到本地桩。
// 桩只实现 composable 用到的四个 API，语义与 harness 的用法一致：
// - reactive：直接返回原对象。computed 是惰性求值，每次读 .value 都
//   重新执行 fn，不需要真正的响应式追踪；
// - computed：惰性 getter，每次读 .value 都重新执行 fn；
// - onMounted/onUnmounted：在无组件实例的 node 环境里真实 Vue 也只
//   告警不执行，composable 的关键写属性路径（ensureObserver →
//   syncStateFromDom → applyToAllRoots）是同步调用，不依赖它们触发，
//   故桩里直接 no-op。
// - inject：3.8.5 补。composable 从 vue 静态 import inject（SDK 解析
//   第二路 inject('moviepilot:sdk')），桩里没有这个导出模块会链接失败；
//   旧 harness 不测 SDK，inject 一律返回 defaultValue（即无 SDK）。
export function reactive(obj) {
  return obj;
}

export function computed(fn) {
  return {
    get value() {
      return fn();
    },
  };
}

export function onMounted(_fn) {}

export function onUnmounted(_fn) {}

export function inject(_key, defaultValue) {
  return defaultValue;
}
