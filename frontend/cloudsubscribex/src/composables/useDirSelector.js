// 3.8.0：115STRM 式目录选择器（复刻原型）。
//
// 复用 115STRM 的 CsxDirSelectorDialog（presentational，props dirDialog +
// 事件 load-dir / navigate-up / select-dir / confirm / close），
// 数据层按 CSX 现有目录接口重写：与 DirectoryDialog.vue 同一份端点
// （GET plugin/{id}/cloud/directories 与 local/directories，
// 返回 {directories: [{name, path}]}），不跨树 import，不碰 115STRM 的
// useDirSelector（它耦合 115STRM 的十余个 pathRefs，CSX 用不上）。
import { reactive } from "vue"

function unwrap(raw) {
  const data = raw?.data && typeof raw.data === "object" && "success" in raw.data ? raw.data : raw
  return data || {}
}

function normalizePath(path) {
  const p = String(path || "/").replace(/\\/g, "/")
  return p.startsWith("/") ? p : `/${p}`
}

export function useDirSelector(api, pluginId) {
  const dirDialog = reactive({
    show: false,
    // false = 115 网盘目录（cloud/directories），true = 本地目录（local/directories）。
    isLocal: false,
    loading: false,
    error: null,
    currentPath: "/",
    items: [],
    selectedPath: "",
    // 确认时回调（path）=> void，由 open 时传入。
    callback: null,
  })

  async function loadDirContent() {
    dirDialog.loading = true
    dirDialog.error = null
    try {
      const query = new URLSearchParams({ path: dirDialog.currentPath || "/" })
      if (!dirDialog.isLocal) query.set("provider", "115")
      const endpoint = dirDialog.isLocal ? "local/directories" : "cloud/directories"
      const response = unwrap(await api.get(`plugin/${pluginId}/${endpoint}?${query}`))
      if (response.success === false) throw new Error(response.message || "读取目录失败")
      const data = response.data?.data || response.data || response
      const list = Array.isArray(data.directories) ? data.directories : []
      dirDialog.items = list
        .map((item) => ({ name: item.name, path: item.path, is_dir: true }))
        .sort((a, b) =>
          String(a.name || "").localeCompare(String(b.name || ""), undefined, { numeric: true, sensitivity: "base" }),
        )
    } catch (error) {
      dirDialog.error = error?.message || String(error)
      dirDialog.items = []
    } finally {
      dirDialog.loading = false
    }
  }

  function open({ isLocal = false, initialPath = "/", callback = null } = {}) {
    dirDialog.isLocal = Boolean(isLocal)
    dirDialog.currentPath = normalizePath(initialPath)
    dirDialog.selectedPath = dirDialog.currentPath
    dirDialog.callback = typeof callback === "function" ? callback : null
    dirDialog.error = null
    dirDialog.show = true
    void loadDirContent()
  }

  function close() {
    dirDialog.show = false
    dirDialog.callback = null
  }

  function navigateUp() {
    const p = normalizePath(dirDialog.currentPath).replace(/\/+$/, "")
    const parent = p.slice(0, p.lastIndexOf("/")) || "/"
    dirDialog.currentPath = parent
    void loadDirContent()
  }

  function selectDir(item) {
    // 点文件夹行 = 进入该目录继续浏览；确认用底部“选择当前目录”。
    if (!item?.path) return
    dirDialog.currentPath = normalizePath(item.path)
    dirDialog.selectedPath = dirDialog.currentPath
    void loadDirContent()
  }

  function confirm() {
    const path = normalizePath(dirDialog.currentPath)
    const cb = dirDialog.callback
    close()
    if (cb) cb(path)
  }

  return { dirDialog, open, close, loadDirContent, navigateUp, selectDir, confirm }
}
