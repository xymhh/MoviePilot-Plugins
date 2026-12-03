// 3.8.4 行为测试：Vue 最小桩（与 3.8.3 harness 同款）。
//
// 桩只实现 composable 用到的四个 API：
// - reactive：直接返回原对象。computed 是惰性求值，每次读 .value 都
//   重新执行 fn，不需要真正的响应式追踪；
// - onMounted/onUnmounted：在无组件实例的 node 环境里真实 Vue 也只
//   告警不执行，composable 的关键写属性路径（ensureObserver →
//   syncStateFromDom → applyToAllRoots）是同步调用，不依赖它们触发，
//   故桩里直接 no-op。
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
