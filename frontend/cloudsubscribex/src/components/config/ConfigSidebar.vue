<template>
        <aside class="config-sidebar csx-sidebar">
          <!-- 3.8.1：桌面端无品牌头（115STRM 参照：侧栏只有搜索框 + 导航）；
            移动端主顶栏隐藏，保留这一行放 返回/关闭（d-md-none）。 -->
          <div class="sidebar-brand d-md-none">
            <span class="sidebar-brand-title">网盘订阅助手配置</span>
            <span :class="['csx-badge', dirty ? 'csx-badge--amber' : 'csx-badge--blue']">
              <span class="csx-badge-dot" />{{ dirty ? "有未保存修改" : "已同步" }}
            </span>
            <v-spacer />
            <button
              type="button"
              class="csx-btn csx-btn--primary csx-btn--sm"
              @click="emit('back-to-overview')">
              <v-icon size="16" icon="mdi-arrow-left" />
              <span>返回总览</span>
            </button>
            <v-btn
              class="mobile-header-btn"
              variant="text"
              size="small"
              density="compact"
              icon="mdi-close"
              title="关闭"
              @click="emit('close')" />
          </div>
          <!-- 3.8.1：原生搜索框（复刻原型 .csx-search-box，主题样式）——
            35px、field 底、hair 描边、圆角 10px，聚焦蓝边 + 光环；
            替代 Vuetify v-text-field；⌘K 聚焦与 v-model 口径不变。 -->
          <div class="csx-search-box">
            <v-icon icon="mdi-magnify" size="16" />
            <input
              ref="sidebarSearchInputRef"
              :value="searchQuery"
              type="text"
              placeholder="搜索设置 (⌘K)"
              aria-label="搜索设置"
              @input="emit('update:searchQuery', $event.target.value)" />
            <button
              v-if="searchQuery"
              type="button"
              aria-label="清除搜索"
              @click="emit('update:searchQuery', '')">
              <v-icon icon="mdi-close-circle" size="16" />
            </button>
          </div>
          <!-- 3.8.1：桌面端导航改走主题 .csx-nav（40px 项 + 26px 渐变图标盒
            .csx-ni + pill 计数 .csx-nav-count，选中态卡片底 + hair2 边框）；
            移动端保持原有单行横滑页签（.sidebar-nav + 胶囊项）。 -->
          <nav :class="isMobile ? 'sidebar-nav' : 'csx-nav'" aria-label="配置导航">
            <!-- 电脑端：带精美分组层级 -->
            <template v-if="!isMobile">
              <div
                v-for="group in navGroups"
                :key="group.name"
                class="csx-nav-group">
                <div class="csx-nav-group-title">{{ group.name }}</div>
                <button
                  v-for="section in group.items"
                  :key="section.value"
                  type="button"
                  class="csx-nav-item"
                  :class="{ 'csx-nav-item--active': activeTab === section.value }"
                  @click="emit('nav-click', section.value, $event)">
                  <span :class="['csx-ni', navTone(section)]">
                    <v-icon :icon="section.icon" size="16" />
                  </span>
                  <span class="csx-nn">{{ section.title }}</span>
                  <!-- 计数 pill（3.5.0 起 Vuetify v-chip；3.8.1 改主题
                    .csx-nav-count；该分类下已开启的开关数，0 不显示；
                    3.7.0：只在该分组 options 加载完后渲染，未就绪不显示） -->
                  <span
                    v-if="sectionCountsReady[section.value] && (sectionCounts[section.value] || 0) > 0"
                    class="csx-nav-count">
                    {{ sectionCounts[section.value] }} 开
                  </span>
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
                      {{ sectionCounts[section.value] }} 开
                    </v-chip>
                  </button>
                </template>
              </div>
            </template>
          </nav>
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
  showSwitch: { type: Boolean, default: false },
  dirty: { type: Boolean, default: false },
  // 3.7.5：侧栏顶部 ⌘K 搜索框绑定的查询（与 Config.vue 的 searchQuery
  // 同一个值；主区搜索框已移到这里，不再另设输入框）。
  searchQuery: { type: String, default: "" },
})
const emit = defineEmits(["nav-click", "switch", "close", "back-to-overview", "update:searchQuery"])

// 3.8.1：导航图标盒色调（复刻原型分组配色）——基础设置蓝 / 订阅同步蓝 /
// 网盘管理粉 / STRM生成蓝 / 其他功能琥珀 / 系统配置绿 / 常用设置蓝。
const NAV_TONES = {
  common: "csx-ni--blue",
  basic: "csx-ni--blue",
  "subscribe-sync": "csx-ni--blue",
  "drive-mgmt": "csx-ni--pink",
  "strm-gen": "csx-ni--blue",
  other: "csx-ni--amber",
  system: "csx-ni--green",
}
function navTone(section) {
  return NAV_TONES[section?.value] || "csx-ni--blue"
}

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
/* 侧边栏：3.8.1 复刻原型左栏 236px 宽度——玻璃底 + blur(14px) +
   padding 14px 12px + gap 12px 由主题 .csx-sidebar 给（见
   styles/csx-theme.css）；这里只留布局骨架（宽/高/flex/滚动），
   不再自设底色与右描边（此前 rgba 底 + border-right 会盖掉玻璃）。 */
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
  overflow-y: auto;
  overflow-x: hidden;
  scrollbar-width: thin;
}

/* 3.8.1：品牌头只在移动端存在（主顶栏隐藏，返回/关闭放这里）；
   桌面端由模板 d-md-none 隐藏。 */
.sidebar-brand {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 6px;
  padding: 2px 4px 0;
  flex-shrink: 0;
  box-sizing: border-box;
}

.sidebar-brand-title {
  font-size: 15px;
  font-weight: 700;
  white-space: nowrap;
}
.sidebar-brand :deep(.csx-btn--sm) {
  padding: 0 8px;
  font-size: 12px;
}

/* 移动端单行横滑页签的容器（桌面端导航走主题 .csx-nav）。 */
.sidebar-nav {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 8px 6px 10px;
  flex: 1 1 auto;
  box-sizing: border-box;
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

/* 激活状态（3.5.0 改回上游：plain Vuetify 平铺底色，不再渐变胶囊）——
   仅移动端横滑页签用；桌面端激活态由主题 .csx-nav-item--active 给。 */
.sidebar-nav-item--active {
  background: rgba(var(--v-theme-primary), 0.12) !important;
  color: rgb(var(--v-theme-primary)) !important;
  font-weight: 600;
}

.sidebar-nav-item--active .sidebar-nav-icon {
  opacity: 1;
  color: rgb(var(--v-theme-primary));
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
  /* 3.8.1：移动端主题 .csx-sidebar 的 14px 12px 内边距与 12px 间距
     不适用（子元素自带边距），清掉，只留横向条带。 */
  .csx-sidebar {
    padding: 0;
    gap: 0;
  }
  .sidebar-brand {
    display: flex !important;
    align-items: center !important;
    justify-content: flex-start !important;
    padding: 8px 10px 2px !important;
    margin-bottom: 0 !important;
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
  /* 3.7.5：移动端侧栏搜索框置于品牌栏之下、单行横滑页签之上，满宽
     （主题 .csx-search-box 是 aside 的直接子元素，横向用 margin 留白）。 */
  .csx-search-box {
    margin: 2px 10px 4px;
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
