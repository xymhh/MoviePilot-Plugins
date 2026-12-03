<template>
        <aside class="config-sidebar">
          <div class="sidebar-brand">
            <div class="sidebar-brand-main">
              <div class="sidebar-brand-badge">
                <v-icon icon="mdi-cloud-cog-outline" color="primary" size="18" class="sidebar-brand-icon" />
              </div>
              <div class="sidebar-brand-text">
                <span class="sidebar-brand-title">网盘订阅助手</span>
                <span class="sidebar-brand-subtitle">CloudSubscribeX</span>
              </div>
            </div>
            <!-- 手机端顶部右侧操作栏（位置正确且直接置顶） -->
            <div class="sidebar-mobile-actions d-md-none">
              <v-btn
                v-if="showSwitch"
                class="mobile-header-btn"
                variant="text"
                size="small"
                density="compact"
                prepend-icon="mdi-arrow-left"
                title="返回详情"
                @click="emit('switch')">
                返回
              </v-btn>
              <v-btn
                class="mobile-header-btn"
                variant="text"
                size="small"
                density="compact"
                icon="mdi-close"
                title="关闭"
                @click="emit('close')" />
            </div>
          </div>
          <!-- 3.7.5：侧栏顶部 ⌘K 搜索框（115STRM 设置页截图为准）——与主区搜索
            同一个 searchQuery（Config.vue 传入），⌘K 聚焦到这里。 -->
          <div class="sidebar-search">
            <v-text-field
              ref="sidebarSearchInputRef"
              :model-value="searchQuery"
              density="compact"
              variant="outlined"
              prepend-inner-icon="mdi-magnify"
              placeholder="搜索设置 (⌘K)"
              clearable
              hide-details
              @update:model-value="emit('update:searchQuery', $event)"
              @click:clear="emit('update:searchQuery', '')" />
          </div>
          <nav class="sidebar-nav" aria-label="配置导航">
            <!-- 电脑端：带精美分组层级 -->
            <template v-if="!isMobile">
              <div
                v-for="group in navGroups"
                :key="group.name"
                class="sidebar-nav-group">
                <div class="sidebar-group-title">{{ group.name }}</div>
                <button
                  v-for="section in group.items"
                  :key="section.value"
                  type="button"
                  class="sidebar-nav-item"
                  :class="{ 'sidebar-nav-item--active': activeTab === section.value }"
                  @click="emit('nav-click', section.value, $event)">
                  <span v-if="activeTab === section.value" class="sidebar-active-pill"></span>
                  <v-icon :icon="section.icon" size="17" class="sidebar-nav-icon" />
                  <span class="sidebar-nav-title">{{ section.title }}</span>
                  <!-- 计数徽标（3.5.0 改回上游：Vuetify v-chip；该分类下已开启的开关数，0 不显示；
                    3.7.0：只在该分组 options 加载完后渲染，未就绪不显示） -->
                  <v-chip
                    v-if="sectionCountsReady[section.value] && (sectionCounts[section.value] || 0) > 0"
                    size="x-small"
                    variant="tonal"
                    color="primary">
                    {{ sectionCounts[section.value] }}
                  </v-chip>
                </button>
              </div>
            </template>
            <!-- 手机端：单行横滑页签（3.7.7 原型定版）——七个模块一排胶囊，
              不换行、超宽左右滑；分组/子项两行已并掉（每组恰好一项，
              两行是重复）；桌面端左侧边栏不受影响。 -->
            <template v-else>
              <div ref="mobileNavTabsRef" class="mobile-nav-tabs" aria-label="模块页签">
                <template v-for="group in navGroups" :key="group.name">
                  <button
                    v-for="section in group.items"
                    :key="section.value"
                    type="button"
                    class="sidebar-nav-item sidebar-nav-item--mobile"
                    :class="{ 'sidebar-nav-item--active': activeTab === section.value }"
                    @click="emit('nav-click', section.value, $event)">
                    <v-icon :icon="section.icon" size="16" class="sidebar-nav-icon" />
                    <span class="sidebar-nav-title">{{ section.title }}</span>
                    <v-chip
                      v-if="sectionCountsReady[section.value] && (sectionCounts[section.value] || 0) > 0"
                      size="x-small"
                      variant="tonal"
                      color="primary">
                      {{ sectionCounts[section.value] }}
                    </v-chip>
                  </button>
                </template>
              </div>
            </template>
          </nav>
          <!-- 3.7.7：全局“显示高级设置”开关已删——高级字段改随所在组收进
            “高级 · 原标题”默认折叠组（fields.js），在主区按组展开，
            不再由侧栏开关整批隐藏/显示。 -->
          <!-- 电脑端左下角全高状态看板卡片（排版饱满高级，不显空旷） -->
          <div class="sidebar-footer">
            <div class="sidebar-status-panel">
              <!-- 顶部：运行状态与版本标签 -->
              <div class="status-panel-top">
                <div class="status-live-badge">
                  <span class="status-live-dot"></span>
                  <span class="status-live-text">运行中</span>
                </div>
                <span v-if="pluginVersion" class="status-version-tag">v{{ pluginVersion }}</span>
              </div>

              <!-- 中部：元数据指标卡片网格 -->
              <div class="status-info-grid">
                <div v-if="pluginAuthor" class="status-info-row">
                  <span class="status-info-label">作者</span>
                  <span class="status-info-value">{{ pluginAuthor }}</span>
                </div>
              </div>

              <!-- 底部：开源社区链接与支持 -->
              <div class="status-panel-links">
                <a
                  v-if="repoUrl"
                  :href="repoUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="status-action-link"
                  title="访问 GitHub 开源项目仓库">
                  <v-icon icon="mdi-github" size="13" class="mr-1" />
                  <span>开源仓库</span>
                  <v-icon icon="mdi-open-in-new" size="10" class="ml-auto opacity-50" />
                </a>
                <a
                  v-if="issuesUrl"
                  :href="issuesUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="status-action-link"
                  title="提交问题反馈或功能建议">
                  <v-icon icon="mdi-help-circle-outline" size="13" class="mr-1" />
                  <span>反馈支持</span>
                  <v-icon icon="mdi-chevron-right" size="12" class="ml-auto opacity-50" />
                </a>
                <a
                  v-else-if="authorUrl && !repoUrl"
                  :href="authorUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="status-action-link"
                  title="访问插件作者主页">
                  <v-icon icon="mdi-account-outline" size="13" class="mr-1" />
                  <span>作者主页</span>
                  <v-icon icon="mdi-open-in-new" size="10" class="ml-auto opacity-50" />
                </a>
              </div>
            </div>
          </div>
        </aside>
</template>

<script setup>
import {nextTick, onMounted, ref, watch} from "vue";

const props = defineProps({
  navGroups: { type: Array, default: () => [] },
  activeTab: { type: String, default: "" },
  isMobile: { type: Boolean, default: false },
  // 每 section 已开启的开关数（{ sectionValue: count }），0 不显示；
  // 3.5.0 用 Vuetify v-chip 渲染（自研 csx-count-badge 已删）。
  sectionCounts: { type: Object, default: () => ({}) },
  // 3.7.0：每 section 的 options 是否已加载完（{ sectionValue: bool }）；
  // 未就绪时不渲染计数徽标，避免 options 未加载完先给一个偏小的数
  //（3.5.1 曾出现 4→9）。由 Config.vue 的 sectionCountsReady 传入。
  sectionCountsReady: { type: Object, default: () => ({}) },
  pluginVersion: { type: String, default: "" },
  pluginAuthor: { type: String, default: "" },
  repoUrl: { type: String, default: "" },
  issuesUrl: { type: String, default: "" },
  authorUrl: { type: String, default: "" },
  showSwitch: { type: Boolean, default: false },
  // 3.7.5：侧栏顶部 ⌘K 搜索框绑定的查询（与 Config.vue 的 searchQuery
  // 同一个值；主区搜索框已移到这里，不再另设输入框）。
  searchQuery: { type: String, default: "" },
})
const emit = defineEmits(["nav-click", "switch", "close", "update:searchQuery"])

const mobileNavTabsRef = ref(null)
const sidebarSearchInputRef = ref(null)

/** 3.7.5：⌘K 聚焦侧栏搜索框（Config.vue 的快捷键入口）。 */
function focusSearch() {
  try {
    sidebarSearchInputRef.value?.focus?.()
  } catch {}
}
defineExpose({ focusSearch })

/** 3.7.7：手机端单行横滑页签（原型定版）。点页签时 Config.vue 的
    onNavClick 已把被点胶囊滚到可见；从首页格子进入某模块时没有点
    击事件，靠这里监听 activeTab 变化——激活项若在可视区外就把它
    滚到行中央（inline center：原型同款；已可见时浏览器不动它）。 */
function scrollActiveNavItemIntoView() {
  const container = mobileNavTabsRef.value
  if (!container) return
  const active = container.querySelector(".sidebar-nav-item--active")
  if (active) active.scrollIntoView({behavior: "smooth", inline: "center", block: "nearest"})
}

watch(
  () => props.activeTab,
  () => nextTick(scrollActiveNavItemIntoView),
)
onMounted(() => nextTick(scrollActiveNavItemIntoView))
</script>

<style scoped>
/* 侧边栏：3.8.0 复刻原型左栏 236px 宽度、清晰层次感左对齐排版 */
.config-sidebar {
  width: 236px !important;
  min-width: 236px !important;
  max-width: 236px !important;
  flex: 0 0 236px !important;
  flex-shrink: 0 !important;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: rgba(var(--v-theme-on-surface), 0.026) !important;
  border-right: 1px solid rgba(var(--v-border-color), 0.12);
  overflow-y: auto;
  overflow-x: hidden;
  scrollbar-width: thin;
}

/* 顶部品牌微徽章与双行排版 */
.sidebar-brand {
  height: 52px;
  min-height: 52px;
  max-height: 52px;
  display: flex;
  align-items: center;
  justify-content: flex-start;
  padding: 0 12px;
  flex-shrink: 0;
  border-bottom: 1px solid rgba(var(--v-border-color), 0.08);
  box-sizing: border-box;
}

.sidebar-brand-main {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;
  overflow: hidden;
}

.sidebar-brand-badge {
  width: 26px;
  height: 26px;
  border-radius: 6px;
  background: rgba(var(--v-theme-primary), 0.12);
  border: 1px solid rgba(var(--v-theme-primary), 0.2);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.sidebar-brand-text {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  line-height: 1.15;
  overflow: hidden;
}

.sidebar-brand-title {
  font-size: 0.835rem;
  font-weight: 700;
  color: rgb(var(--v-theme-on-surface));
  white-space: nowrap;
  letter-spacing: -0.01em;
  text-align: left;
}

.sidebar-brand-subtitle {
  font-size: 0.58rem;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  color: rgba(var(--v-theme-on-surface), 0.42);
  letter-spacing: 0.02em;
  text-align: left;
}

/* 3.7.5：侧栏顶部 ⌘K 搜索（115STRM 截图为准）——品牌栏之下、导航之上；
   162px 窄栏内只留短占位文，输入框圆角 8px。 */
.sidebar-search {
  flex: 0 0 auto;
  padding: 10px 8px 2px;
  box-sizing: border-box;
}

.sidebar-search :deep(.v-field) {
  border-radius: 8px;
}

.sidebar-search :deep(.v-field__input) {
  font-size: 0.8125rem;
  min-height: 34px;
}

/* 结构化分组与导航列表 */
.sidebar-nav {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 8px 6px 10px;
  flex: 1 1 auto;
  box-sizing: border-box;
}

.sidebar-nav-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.sidebar-group-title {
  padding: 4px 10px 2px;
  text-align: left;
  font-size: 0.6875rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: rgba(var(--v-theme-on-surface), 0.42);
  text-transform: uppercase;
  user-select: none;
}

.sidebar-nav-item {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: flex-start;
  width: 100%;
  height: 35px;
  padding: 0 10px;
  gap: 8px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.72);
  font-size: 0.8125rem;
  font-weight: 500;
  cursor: pointer;
  text-align: left;
  user-select: none;
  transition: all 0.16s cubic-bezier(0.4, 0, 0.2, 1);
  box-sizing: border-box;
}

.sidebar-nav-icon {
  margin-right: 0;
  color: inherit;
  opacity: 0.75;
  flex-shrink: 0;
  font-size: 16px !important;
  transition: transform 0.16s ease, opacity 0.16s ease;
}

.sidebar-nav-title {
  flex: 1 1 auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: left;
}

.sidebar-nav-item:hover:not(.sidebar-nav-item--active) {
  background: rgba(var(--v-theme-on-surface), 0.05);
  color: rgb(var(--v-theme-on-surface));
}

.sidebar-nav-item:hover:not(.sidebar-nav-item--active) .sidebar-nav-icon {
  opacity: 0.95;
  transform: scale(1.06);
}

/* 激活状态（3.5.0 改回上游：plain Vuetify 平铺底色，不再渐变胶囊） */
.sidebar-nav-item--active {
  background: rgba(var(--v-theme-primary), 0.12) !important;
  color: rgb(var(--v-theme-primary)) !important;
  font-weight: 600;
}

.sidebar-nav-item--active .sidebar-nav-icon {
  opacity: 1;
  color: rgb(var(--v-theme-primary));
}

.sidebar-active-pill {
  position: absolute;
  left: 0;
  top: 9px;
  bottom: 9px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: rgb(var(--v-theme-primary));
}

/* 左下角全高状态看板卡片（占满下方空白，排版饱满高级） */
.sidebar-footer {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  padding: 8px 8px 12px;
  box-sizing: border-box;
}

.sidebar-status-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 9px 10px;
  background: rgba(var(--v-theme-on-surface), 0.025);
  border: 1px solid rgba(var(--v-border-color), 0.08);
  border-radius: 9px;
  user-select: none;
  transition: all 0.2s ease;
}

.sidebar-status-panel:hover {
  background: rgba(var(--v-theme-on-surface), 0.045);
  border-color: rgba(var(--v-border-color), 0.16);
}

.status-panel-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.status-live-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.status-live-dot {
  width: 6.5px;
  height: 6.5px;
  border-radius: 50%;
  background-color: #10b981;
  box-shadow: 0 0 0 2px rgba(16, 185, 129, 0.2);
  animation: live-pulse 2s infinite ease-in-out;
}

@keyframes live-pulse {
  0%, 100% {
    transform: scale(1);
    box-shadow: 0 0 0 2px rgba(16, 185, 129, 0.25);
  }
  50% {
    transform: scale(1.15);
    box-shadow: 0 0 0 4px rgba(16, 185, 129, 0.1);
  }
}

.status-live-text {
  font-size: 0.72rem;
  font-weight: 600;
  color: rgba(var(--v-theme-on-surface), 0.75);
}

.status-version-tag {
  font-size: 0.6875rem;
  font-weight: 600;
  padding: 1px 5px;
  border-radius: 4px;
  background: rgba(var(--v-theme-primary), 0.12);
  color: rgb(var(--v-theme-primary));
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

.status-info-grid {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 5px 0;
  border-top: 1px dashed rgba(var(--v-border-color), 0.1);
  border-bottom: 1px dashed rgba(var(--v-border-color), 0.1);
}

.status-info-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 0.6875rem;
  line-height: 1.3;
}

.status-info-label {
  color: rgba(var(--v-theme-on-surface), 0.45);
}

.status-info-value {
  color: rgba(var(--v-theme-on-surface), 0.78);
  font-weight: 500;
}

.status-panel-links {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.status-action-link {
  display: flex;
  align-items: center;
  font-size: 0.6875rem;
  color: rgba(var(--v-theme-on-surface), 0.65);
  text-decoration: none;
  padding: 3px 4px;
  border-radius: 4px;
  transition: all 0.15s ease;
}

.status-action-link:hover {
  color: rgb(var(--v-theme-primary)) !important;
  background: rgba(var(--v-theme-primary), 0.08);
}

@media (max-width: 768px) {
  .config-sidebar {
    width: 100% !important;
    min-width: 0 !important;
    max-width: 100% !important;
    flex: 0 0 auto !important;
    height: auto !important;
    min-height: auto !important;
    border-right: none !important;
    border-bottom: 1px solid rgba(var(--v-border-color), 0.08) !important;
    background: transparent !important;
    overflow: hidden !important;
  }
  /* 移动端彻底隐藏左下角元数据卡片 */
  .sidebar-footer {
    display: none !important;
  }
  .sidebar-brand {
    display: flex !important;
    align-items: center !important;
    justify-content: space-between !important;
    padding: 10px 12px 6px !important;
    border-bottom: none !important;
    margin-bottom: 0 !important;
  }
  .sidebar-brand-badge {
    width: 24px;
    height: 24px;
    border-radius: 6px;
  }
  .sidebar-brand-main {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .sidebar-brand-title {
    font-size: 0.875rem;
    font-weight: 600;
  }
  .sidebar-mobile-actions {
    display: flex;
    align-items: center;
    gap: 2px;
  }
  .mobile-header-btn {
    font-size: 0.78125rem !important;
    padding: 0 6px !important;
    height: 28px !important;
    min-height: 28px !important;
    color: rgba(var(--v-theme-on-surface), 0.75) !important;
    border-radius: 6px !important;
  }
  /* 1.7.108：导航本是两行；3.7.7 原型定版并成单行横滑页签——七个模块
     一排胶囊，超宽左右滑，不换行。 */
  /* v1.29.3：两行 chip 导航收紧间距/高度，省纵向空间；子项行加
     scroll-padding，激活项滚到可见时两端各留 10px，不贴边截断。 */
  .sidebar-nav {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 2px 10px 6px;
    overflow: visible;
    white-space: normal;
  }
  .sidebar-nav::-webkit-scrollbar {
    display: none;
  }
  /* 3.7.7：单行横滑页签——flex 不换行、横向可滚动、滚动条隐藏。 */
  .mobile-nav-tabs {
    display: flex;
    flex-wrap: nowrap;
    gap: 4px;
    overflow-x: auto;
    scrollbar-width: none;
    scroll-padding-inline: 10px;
  }
  .mobile-nav-tabs::-webkit-scrollbar {
    display: none;
  }
  .sidebar-nav-item {
    width: 100%;
    height: 44px;
    padding: 0 14px;
    gap: 6px;
    justify-content: center;
    font-size: 0.8125rem;
    border-radius: 8px;
    text-align: center;
  }
  .sidebar-nav-item--mobile {
    flex: 0 0 auto;
    width: auto;
    min-width: 76px;
    max-width: 46vw;
    height: 44px;
    white-space: nowrap;
    /* 3.7.7：单行横滑页签是胶囊形态（原型同款 999px 圆角）。 */
    border-radius: 999px;
  }
  .sidebar-nav-title {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* 移动端横向 Tab 栏严禁显示 > 指示箭头与侧边指示条 */
  .sidebar-active-indicator,
  .sidebar-active-pill {
    display: none !important;
  }
  .sidebar-brand-subtitle {
    display: none !important;
  }
  /* 3.7.5：移动端侧栏搜索框置于品牌栏之下、单行横滑页签之上，满宽。 */
  .sidebar-search {
    padding: 2px 10px 4px;
  }
  .sidebar-nav-item--active::before {
    display: none !important;
  }
  .sidebar-nav-icon {
    margin-right: 5px;
    font-size: 15px !important;
  }
}
</style>
