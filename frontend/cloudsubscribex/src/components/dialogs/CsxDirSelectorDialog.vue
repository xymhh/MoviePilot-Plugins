<!-- 3.9.8：目录选择器（原型 L-4）——.overlay/.sheet.wide + .crumbs
  面包屑 / 输入路径双模式 + .finder 文件夹列表，不再用 v-dialog/v-card。
  Teleport 到 body，避免被页签滚动容器裁剪。目录数据走真实接口
  （useDirSelector：GET /cloud/directories 或 /local/directories），
  本文件不写死目录树。props/emits 不变。 -->
<template>
  <Teleport to="body">
    <div
      v-if="dirDialog.show"
      class="overlay csx-scope"
      :data-csx-theme="themeMode"
      @click.self="$emit('close')">
      <div class="sheet wide" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <h3>{{ dirDialog.isLocal ? "选择本地目录" : "选择 115 网盘目录" }}</h3>
          <span :class="['badge', dirDialog.isLocal ? 'blue' : 'pink']">
            {{ dirDialog.isLocal ? "Local" : "115 Cloud" }}
          </span>
          <span class="spacer" />
          <button
            type="button"
            class="btn subtle sm"
            :title="editPathMode ? '切换为面包屑导航' : '手动输入或粘贴完整路径'"
            @click="editPathMode = !editPathMode">
            {{ editPathMode ? "面包屑" : "输入路径" }}
          </button>
          <button type="button" class="btn ghost icon sm" aria-label="关闭" @click="$emit('close')">✕</button>
        </div>

        <div class="sheet-body">
          <!-- 面包屑导航 / 直接输入路径（原型 L-4 双模式） -->
          <div v-if="editPathMode" class="csx-dir-path-input">
            <input
              v-model="dirDialog.currentPath"
              class="field mono"
              type="text"
              placeholder="当前目录完整路径（按回车跳转）"
              @keyup.enter="$emit('load-dir')" />
            <button type="button" class="btn tonal sm" @click="$emit('load-dir')">跳转</button>
          </div>

          <div v-else class="crumbs">
            <button
              type="button"
              :class="{ active: breadcrumbs.length === 0 }"
              @click="jumpToCrumb(rootToken)">
              {{ rootToken }}
            </button>
            <template v-for="(crumb, idx) in breadcrumbs" :key="crumb.fullPath">
              <span class="sep">›</span>
              <button type="button" @click="jumpToCrumb(crumb.fullPath)">
                {{ crumb.label }}
              </button>
            </template>
          </div>

          <!-- 当前目录内即时筛选文件夹 -->
          <div class="search-box csx-dir-filter">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4.5 4.5" /></svg>
            <input
              v-model="filterQuery"
              type="text"
              placeholder="在当前目录下筛选文件夹..." />
            <button
              v-if="filterQuery"
              type="button"
              class="btn ghost icon sm"
              aria-label="清空筛选"
              @click="filterQuery = ''">
              ✕
            </button>
          </div>

          <!-- 加载态 -->
          <div v-if="dirDialog.loading" class="csx-dir-loading">
            <div class="progress"><i class="indeterminate" /></div>
            <span>正在读取目录列表...</span>
          </div>

          <!-- Finder 文件夹列表 -->
          <div v-else class="finder">
            <button v-if="canGoUp" type="button" class="frow up" @click="handleNavigateUp">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5m0 0l-6 6m6-6l6 6" /></svg>
              <span>返回上级目录</span>
            </button>

            <button
              v-for="(item, index) in filteredItems"
              :key="item.path || index"
              type="button"
              class="frow"
              :disabled="!item.is_dir"
              @click="handleSelectDir(item)">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 6.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-11z" /></svg>
              <span>{{ item.name }}</span>
            </button>

            <div v-if="!filteredItems.length" class="empty">
              {{ filterQuery ? "没有匹配筛选条件的子目录" : "当前目录没有子文件夹或访问受限" }}
            </div>
          </div>

          <div
            v-if="disableRoot && dirDialog.currentPath === '/' && !dirDialog.isLocal"
            class="banner warn flat">
            <span>115离线下载不支持选择根目录，请选择或进入一个子目录。</span>
          </div>

          <div v-if="dirDialog.error" class="banner error flat">
            <span>{{ dirDialog.error }}</span>
          </div>
        </div>

        <div class="sheet-foot">
          <button type="button" class="btn subtle sm" @click="$emit('close')">取消</button>
          <span class="spacer" />
          <span class="csx-dir-selected-preview mono" :title="dirDialog.currentPath">
            {{ dirDialog.currentPath || "/" }}
          </span>
          <button
            type="button"
            class="btn primary sm"
            :disabled="
              !dirDialog.currentPath ||
              dirDialog.loading ||
              (disableRoot && dirDialog.currentPath === '/' && !dirDialog.isLocal)
            "
            @click="$emit('confirm')">
            选择当前目录
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { ref, computed, watch } from "vue"
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"
const { themeMode } = useCsxHostTheme()

const props = defineProps({
  dirDialog: { type: Object, required: true },
  disableRoot: { type: Boolean, default: false },
})

const emit = defineEmits(["load-dir", "navigate-up", "select-dir", "confirm", "close"])

const filterQuery = ref("")
const editPathMode = ref(false)

watch(
  () => props.dirDialog.currentPath,
  () => {
    filterQuery.value = ""
  },
)

const canGoUp = computed(() => {
  const p = props.dirDialog.currentPath
  return p && p !== "/" && p !== "C:\\" && p !== "C:/"
})

const rootToken = computed(() => {
  const p = String(props.dirDialog.currentPath || "/").replace(/\\/g, "/")
  const winMatch = p.match(/^([a-zA-Z]:)\/?/)
  return winMatch ? `${winMatch[1]}/` : "/"
})

const breadcrumbs = computed(() => {
  const raw = String(props.dirDialog.currentPath || "/").replace(/\\/g, "/")
  const isWin = /^[a-zA-Z]:/.test(raw)
  const stripped = isWin ? raw.replace(/^[a-zA-Z]:\/?/, "") : raw.replace(/^\/+/, "")
  const parts = stripped.split("/").filter(Boolean)
  let acc = isWin ? rootToken.value.replace(/\/$/, "") : ""
  return parts.map((seg) => {
    acc = `${acc}/${seg}`
    return {
      label: seg,
      fullPath: acc,
    }
  })
})

const filteredItems = computed(() => {
  const items = Array.isArray(props.dirDialog.items) ? props.dirDialog.items : []
  const q = filterQuery.value.trim().toLowerCase()
  if (!q) return items
  return items.filter((item) =>
    String(item.name || "")
      .toLowerCase()
      .includes(q),
  )
})

const jumpToCrumb = (targetPath) => {
  if (props.dirDialog.loading) return
  props.dirDialog.currentPath = targetPath
  emit("load-dir")
}

const handleNavigateUp = () => {
  filterQuery.value = ""
  emit("navigate-up")
}

const handleSelectDir = (item) => {
  filterQuery.value = ""
  emit("select-dir", item)
}
</script>

<style scoped>
.csx-dir-path-input {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 10px;
}
.csx-dir-path-input .field {
  flex: 1;
  min-width: 0;
}

.csx-dir-filter {
  margin-bottom: 10px;
}
.csx-dir-filter input {
  min-height: 0;
}

.csx-dir-loading {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 36px 16px;
  font-size: 0.82rem;
  color: var(--text2);
}
.csx-dir-loading .progress > i.indeterminate {
  width: 40% !important;
  animation: csx-dir-indeterminate 1.4s ease-in-out infinite alternate;
}
@keyframes csx-dir-indeterminate {
  from { margin-left: 0; }
  to { margin-left: 60%; }
}

.sheet-foot .spacer {
  flex: 1;
}

.csx-dir-selected-preview {
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.75rem;
  color: var(--text2);
}

@media (max-width: 599px) {
  .csx-dir-selected-preview {
    display: none;
  }
}
</style>
