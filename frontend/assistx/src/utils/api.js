// 宿主通过 api prop 注入 MP 请求对象；本文件只做响应解包与路径拼接。
export function unwrap(raw) {
  if (raw?.success !== undefined) return raw;
  if (raw?.data?.success !== undefined) return raw.data;
  return raw || {};
}

export function apiPath(pluginId, path) {
  const id = encodeURIComponent(pluginId || "ZhuShouX");
  const suffix = String(path || "").replace(/^\/+/, "");
  return `plugin/${id}/${suffix}`;
}

export async function apiGet(api, pluginId, path, params) {
  const query = params
    ? `?${new URLSearchParams(
        Object.entries(params)
          .filter(([, v]) => v !== undefined && v !== null && v !== "")
          .map(([k, v]) => [k, String(v)]),
      ).toString()}`
    : "";
  return unwrap(await api.get(apiPath(pluginId, path) + query));
}

export async function apiPost(api, pluginId, path, body = {}) {
  return unwrap(await api.post(apiPath(pluginId, path), body));
}

// 路径参数统一编码，任务 id 含空格/斜杠也不会破坏路由。
export function apiPostPath(api, pluginId, path, taskId, action, body = {}) {
  return apiPost(
    api, pluginId,
    `${path}/${encodeURIComponent(taskId)}/${encodeURIComponent(action)}`,
    body,
  );
}
