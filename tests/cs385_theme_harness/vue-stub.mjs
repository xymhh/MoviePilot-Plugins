// 3.8.5 行为测试：Vue 最小桩（与 3.8.3/3.8.4 harness 同款，另加 inject）。
//
// 桩只实现 composable 用到的 API：
// - reactive：直接返回原对象。computed 是惰性求值，每次读 .value 都
//   重新执行 fn，不需要真正的响应式追踪；
// - onMounted/onUnmounted：在无组件实例的 node 环境里真实 Vue 也只
//   告警不执行，composable 的关键写属性路径是同步调用，不依赖它们触发，
//   故桩里直接 no-op；
// - inject：3.8.5 新增。宿主在应用级 provide(PLUGIN_HOST_SDK_KEY, sdk)，
//   key 是 "moviepilot:sdk"；桩按全局开关 __csxInjectedSdk 返回注入的
//   SDK（未设置时返回 undefined，即无 SDK，走 fallback）。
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

export function inject(key, defaultValue) {
  if (key === "moviepilot:sdk" && globalThis.__csxInjectedSdk !== undefined) {
    return globalThis.__csxInjectedSdk;
  }
  return defaultValue;
}
