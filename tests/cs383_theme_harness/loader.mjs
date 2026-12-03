// 3.8.3 行为测试：模块解析钩子。把裸导入 "vuetify" 与 "vue" 重定向到
// 本地桩，其余走真实解析，跑的是真实 composable。
// CI 环境没有 node_modules（不跑 pnpm install），"vue" 也必须桩掉，
// 否则真实 composable 的 `import ... from "vue"` 在 CI 里报
// ERR_MODULE_NOT_FOUND（3.8.3 首轮 CI 唯一失败就是它）。
export async function resolve(specifier, context, nextResolve) {
  if (specifier === "vuetify") {
    return {
      url: new URL("./vuetify-stub.mjs", import.meta.url).href,
      shortCircuit: true,
    };
  }
  if (specifier === "vue") {
    return {
      url: new URL("./vue-stub.mjs", import.meta.url).href,
      shortCircuit: true,
    };
  }
  return nextResolve(specifier, context);
}
