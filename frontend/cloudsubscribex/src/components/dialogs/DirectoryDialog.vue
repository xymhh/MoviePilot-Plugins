<!-- 3.9.8：目录树选择器——复刻原型 L-4 弹层形态
  （.overlay/.sheet.wide + .sheet-head/.sheet-body/.sheet-foot +
  .finder 树），不再用 v-dialog/v-card/v-list/v-text-field。
  Teleport 到 body。目录走真实接口（GET /cloud/directories 或
  /local/directories，可新建：POST /cloud/directories/create 或
  /local/directories/create），不写死目录树。props/emits 不变。 -->
<template>
  <Teleport to="body">
    <div
      v-if="visible"
      class="overlay csx-scope"
      :data-csx-theme="themeMode"
      @click.self="visible = false">
      <div class="sheet wide" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <h3>{{ dialogTitle }}</h3>
          <button type="button" class="btn ghost icon sm" aria-label="关闭" @click="visible = false">✕</button>
        </div>

        <div class="sheet-body">
          <div class="ld" style="margin-bottom: 10px">
            {{ isLocalMode ? "支持浏览本地存储并可直接新建子文件夹" : "支持浏览当前网盘转存目录并可新建文件夹" }}
          </div>
          <div class="directory-browser" :class="{ 'has-providers': providerItems.length > 1 }">
            <div v-if="providerItems.length > 1" class="provider-list">
              <div class="provider-list-title">网盘服务商</div>
              <button
                v-for="item in providerItems"
                :key="item.value"
                type="button"
                :class="['provider-item', { active: selectedProvider === item.value }]"
                :disabled="loading"
                @click="selectProvider(item.value)">
                <span class="provider-item-title">{{ item.title }}</span>
                <span class="provider-item-sub">
                  {{ item.value === (targetProvider || provider) ? "目标网盘" : "跨盘转存" }}
                </span>
              </button>
            </div>
            <div class="directory-pane">
              <div class="directory-path-row">
                <input
                  v-model="currentPath"
                  class="field mono"
                  type="text"
                  placeholder="当前路径"
                  :disabled="loading"
                  @keyup.enter="loadDirectories(currentPath)" />
                <button
                  v-if="allowCreate"
                  type="button"
                  class="btn subtle sm"
                  title="新建文件夹"
                  :disabled="loading || createLoading"
                  @click.stop="openCreateDirectoryDialog">
                  ＋ 新建
                </button>
                <button
                  type="button"
                  class="btn subtle sm"
                  title="刷新"
                  :disabled="loading || createLoading"
                  @click.stop="refreshDirectories">
                  {{ loading ? "刷新中…" : "刷新" }}
                </button>
              </div>
              <div v-if="loading && !treeRoot.loaded" class="directory-loading">
                <div class="progress"><i class="indeterminate" /></div>
                <span>正在读取目录列表...</span>
              </div>
              <div v-else class="finder directory-list">
                <DirectoryTreeNode
                  :node="treeRoot"
                  :selected-path="currentPath"
                  :disabled="loading || createLoading"
                  @select="selectTreeNode"
                  @toggle="toggleTreeNode" />
              </div>
            </div>
          </div>
          <div v-if="errorMessage" class="banner error flat">
            <span>{{ errorMessage }}</span>
          </div>
        </div>
        <div class="sheet-foot">
          <span class="mono" style="font-size: 0.76rem; color: var(--text2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
            选中：{{ currentPath }}
          </span>
          <span class="spacer" />
          <button type="button" class="btn ghost sm" @click="visible = false">取消</button>
          <button
            type="button"
            class="btn primary sm"
            :disabled="!currentPath || loading"
            @click="selectDirectory">
            选择此目录
          </button>
        </div>
      </div>
    </div>
  </Teleport>

  <Teleport to="body">
    <div
      v-if="createDirectoryVisible"
      class="overlay csx-scope"
      :data-csx-theme="themeMode">
      <div class="sheet" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <h3>新建文件夹</h3>
          <button
            type="button"
            class="btn ghost icon sm"
            aria-label="关闭"
            :disabled="createLoading"
            @click="closeCreateDirectoryDialog">
            ✕
          </button>
        </div>
        <div class="sheet-body">
          <input
            v-model="newDirectoryName"
            class="field"
            type="text"
            placeholder="请输入文件夹名称"
            :disabled="createLoading"
            @keyup.enter="createDirectory" />
          <div v-if="createDirectoryError" class="banner error flat">
            <span>{{ createDirectoryError }}</span>
          </div>
        </div>
        <div class="sheet-foot">
          <span class="spacer" />
          <button type="button" class="btn ghost sm" :disabled="createLoading" @click="closeCreateDirectoryDialog">取消</button>
          <button
            type="button"
            class="btn primary sm"
            :disabled="!newDirectoryName.trim() || createLoading"
            @click="createDirectory">
            {{ createLoading ? "创建中…" : "创建" }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import {computed, ref, watch} from "vue";
import DirectoryTreeNode from "./DirectoryTreeNode.vue";
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js";
const { themeMode } = useCsxHostTheme();

const props = defineProps({
  modelValue: {type: Boolean, default: false},
  api: {type: [Object, Function], required: true},
  mode: {type: String, default: "cloud"}, // "cloud" 或 "local"
  provider: {type: String, default: ""},
  targetProvider: {type: String, default: ""},
  initialPath: {type: String, default: "/"},
  pluginId: {type: String, default: "CloudSubscribeX"},
  title: {type: String, default: ""},
  allowCreate: {type: Boolean, default: true},
  providers: {type: Array, default: () => []},
})
const emit = defineEmits(["update:modelValue", "select"]);
const isLocalMode = computed(() => props.mode === "local");
const dialogTitle = computed(() => {
  if (props.title) return props.title;
  return isLocalMode.value ? "选择本地存储目录" : "选择网盘转存路径";
});
const currentPath = ref("/");
const selectedProvider = ref("");
const loading = ref(false);
const errorMessage = ref("");
const createDirectoryVisible = ref(false);
const newDirectoryName = ref("");
const createDirectoryError = ref("");
const createLoading = ref(false);

function directoryNode(source = {}, fallbackPath = "/") {
  const rootLabel = isLocalMode.value ? "本地根目录" : "网盘根目录";
  return {
    id: String(source.id || source.path || fallbackPath),
    name: String(source.name || (fallbackPath === "/" ? rootLabel : fallbackPath.split("/").pop())),
    path: String(source.path || fallbackPath),
    children: [],
    expanded: fallbackPath === "/",
    loaded: false,
    loading: false,
  }
}

const treeRoot = ref(directoryNode({}, "/"));

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit("update:modelValue", value),
})
const providerItems = computed(() => {
  if (isLocalMode.value) return [];
  if (Array.isArray(props.providers) && props.providers.length) return props.providers;
  return props.provider ? [{title: props.provider, value: props.provider}] : [];
})

function unwrap(raw) {
  if (raw?.data && typeof raw.data === "object" && "success" in raw.data) return raw.data;
  return raw || {};
}

function normalizePath(path) {
  const parts = String(path || "/")
    .replace(/\\/g, "/")
    .split("/")
    .filter(Boolean);
  return parts.length ? `/${parts.join("/")}` : "/";
}

function findTreeNode(path, node = treeRoot.value) {
  const normalized = normalizePath(path);
  if (node.path === normalized) return node;
  for (const child of node.children) {
    const matched = findTreeNode(normalized, child);
    if (matched) return matched;
  }
  return null;
}

function ensureTreePath(path) {
  const normalized = normalizePath(path);
  let node = treeRoot.value;
  let current = "";
  for (const part of normalized.split("/").filter(Boolean)) {
    current = `${current}/${part}`;
    let child = node.children.find((item) => item.path === current);
    if (!child) {
      child = directoryNode({name: part, path: current}, current);
      node.children.push(child);
    }
    node.expanded = true;
    node = child;
  }
  return node;
}

async function loadTreeNode(node, force = false) {
  if (!node || node.loading || (!force && node.loaded)) return;
  loading.value = true;
  node.loading = true;
  errorMessage.value = "";
  try {
    const query = new URLSearchParams({
      path: node.path,
    })
    if (!isLocalMode.value) {
      query.set("provider", selectedProvider.value || props.provider || "");
    }
    if (force) query.set("refresh", "true");
    const endpoint = isLocalMode.value ? "local/directories" : "cloud/directories";
    const response = unwrap(await props.api.get(`plugin/${props.pluginId}/${endpoint}?${query}`));
    if (response.success === false) throw new Error(response.message || "读取目录失败");
    const data = response.data?.data || response.data || response;
    const previous = new Map(node.children.map((item) => [item.path, item]));
    node.children = (Array.isArray(data.directories) ? data.directories : [])
      .sort((left, right) =>
        String(left.name || "").localeCompare(String(right.name || ""), undefined, {
          numeric: true,
          sensitivity: "base",
        }),
      )
      .map((item) => previous.get(item.path) || directoryNode(item, item.path))
    node.loaded = true;
  } catch (error) {
    errorMessage.value = error.message || String(error);
  } finally {
    node.loading = false;
    loading.value = false;
  }
}

async function loadDirectories(path, force = false) {
  const normalized = normalizePath(path);
  if (!treeRoot.value.loaded) await loadTreeNode(treeRoot.value);
  const node = findTreeNode(normalized) || ensureTreePath(normalized);
  currentPath.value = normalized;
  node.expanded = true;
  await loadTreeNode(node, force);
}

function refreshDirectories() {
  const node = findTreeNode(currentPath.value) || treeRoot.value;
  loadTreeNode(node, true);
}

function selectTreeNode(node) {
  currentPath.value = normalizePath(node?.path);
}

async function toggleTreeNode(node) {
  if (!node || node.loading) return;
  node.expanded = !node.expanded;
  if (node.expanded) await loadTreeNode(node);
}

function selectProvider(provider) {
  const value = String(provider || "").trim();
  if (!value || value === selectedProvider.value || loading.value) return;
  selectedProvider.value = value;
  currentPath.value = "/";
  treeRoot.value = directoryNode({}, "/");
  loadDirectories("/");
}

function openCreateDirectoryDialog() {
  newDirectoryName.value = "";
  createDirectoryError.value = "";
  createDirectoryVisible.value = true;
}

function closeCreateDirectoryDialog() {
  if (createLoading.value) return;
  createDirectoryVisible.value = false;
}

async function createDirectory() {
  if (createLoading.value) return;
  const folderName = newDirectoryName.value.trim();
  if (!folderName) {
    createDirectoryError.value = "文件夹名称不能为空";
    return;
  }
  createLoading.value = true;
  createDirectoryError.value = "";
  const directoryPath = currentPath.value || "/";
  try {
    const endpoint = isLocalMode.value ? "local/directories/create" : "cloud/directories/create";
    const payload = {
      path: directoryPath,
      name: folderName,
    };
    if (!isLocalMode.value) {
      payload.provider = selectedProvider.value || props.provider || "";
    }
    const response = unwrap(
      await props.api.post(`plugin/${props.pluginId}/${endpoint}`, payload),
    )
    if (response.success === false) throw new Error(response.message || "创建文件夹失败");
    createDirectoryVisible.value = false;
    newDirectoryName.value = "";
    await loadDirectories(directoryPath, true);
  } catch (error) {
    createDirectoryError.value = error.message || String(error);
  } finally {
    createLoading.value = false;
  }
}

function selectDirectory() {
  emit("select", currentPath.value || "/", selectedProvider.value || props.provider || "");
}

watch(
  () => props.modelValue,
  (value) => {
    if (value) {
      selectedProvider.value = String(props.provider || providerItems.value[0]?.value || "").trim();
      currentPath.value = String(props.initialPath || "/").trim() || "/";
      treeRoot.value = directoryNode({}, "/");
      loadDirectories(currentPath.value);
    } else {
      createDirectoryVisible.value = false;
      newDirectoryName.value = "";
      createDirectoryError.value = "";
    }
  },
  {immediate: true},
)
</script>

<style scoped>
.directory-browser {
  display: flex;
  gap: 12px;
  min-height: 340px;
}

.directory-pane {
  flex: 1 1 auto;
  min-width: 0;
}

.directory-path-row {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 10px;
}
.directory-path-row .field {
  flex: 1;
  min-width: 0;
}

.provider-list {
  width: 140px;
  flex: 0 0 140px;
  overflow-y: auto;
  border: 1px solid var(--hair);
  border-radius: 12px;
  padding: 6px;
}

.provider-list-title {
  font-size: 0.72rem;
  font-weight: 640;
  color: var(--text2);
  padding: 6px 8px 4px;
}

.provider-item {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 1px;
  width: 100%;
  text-align: left;
  background: none;
  border: none;
  border-radius: 9px;
  padding: 7px 9px;
  cursor: pointer;
  font: inherit;
  color: var(--text);
}
.provider-item:hover {
  background: rgba(46, 184, 240, 0.07);
}
.provider-item.active {
  background: rgba(46, 184, 240, 0.14);
}
.provider-item:disabled {
  opacity: 0.42;
}
.provider-item-title {
  font-size: 0.82rem;
  font-weight: 560;
}
.provider-item-sub {
  font-size: 0.7rem;
  color: var(--text3);
}

.directory-list {
  max-height: 300px;
  overflow-y: auto;
  padding: 5px;
}

.directory-loading {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 10px;
  min-height: 200px;
  font-size: 0.82rem;
  color: var(--text2);
}
.directory-loading .progress > i.indeterminate {
  width: 40% !important;
  animation: csx-dir2-indeterminate 1.4s ease-in-out infinite alternate;
}
@keyframes csx-dir2-indeterminate {
  from { margin-left: 0; }
  to { margin-left: 60%; }
}

.sheet-foot .spacer {
  flex: 1;
}

/* 窄屏（手机）：网盘列表与目录区上下堆叠，避免横向挤压溢出。 */
@media (max-width: 600px) {
  .directory-browser {
    flex-direction: column;
    min-height: 0;
  }

  .provider-list {
    width: 100%;
    flex: none;
    max-height: 132px;
  }
}
</style>
