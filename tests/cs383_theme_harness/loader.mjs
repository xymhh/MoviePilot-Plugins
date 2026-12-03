// 3.8.3 行为测试：模块解析钩子。只把裸导入 "vuetify" 重定向到本地桩，
// 其余（vue 等）走真实 node_modules 解析，跑的是真实 composable。
export async function resolve(specifier, context, nextResolve) {
  if (specifier === "vuetify") {
    return {
      url: new URL("./vuetify-stub.mjs", import.meta.url).href,
      shortCircuit: true,
    };
  }
  return nextResolve(specifier, context);
}
