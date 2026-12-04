<!-- 3.9.8：左栏按复刻原型 .sidebar 重做（原 .csx-nav / 移动端胶囊页签 /
  品牌头已删）：
  - 宽 236px 玻璃底 blur(14px)，≤960px 变横条（原型 CSS 媒体查询接管）；
  - 搜索框 .search-box（35px）+ 下拉 .search-results（最多 9 条，点按定位，
    不再是整区替换）；⌘K 聚焦、Esc 清空失焦；
  - 导航 .nav：6 个 .nav-item 平铺（组头不单行），26px 渐变图标盒 .ni
    （basic/sub 蓝、cloud 粉、extra 琥珀、system 绿）+ 名称 .nn + 计数徽章
    .nav-count；basic 显示“开/关”，其余显示“N 开”（0 也显示，按原型口径）。
  props/emits 与旧版一致，新增 searchResults prop 与 search-select 事件。 -->
<template>
  <aside class="sidebar config-sidebar">
    <div class="search-wrap">
      <div class="search-box">
        <v-icon icon="mdi-magnify" size="15" />
        <input
          ref="sidebarSearchInputRef"
          :value="searchQuery"
          type="text"
          placeholder="搜索功能、路径或配置 (⌘K)"
          aria-label="搜索设置"
          @input="emit('update:searchQuery', $event.target.value)"
          @focus="searchFocused = true"
          @blur="onSearchBlur"
          @keydown.esc="emit('update:searchQuery', '')">
        <button
          v-if="searchQuery"
          type="button"
          class="search-clear"
          aria-label="清除搜索"
          @click="emit('update:searchQuery', '')">
          <v-icon icon="mdi-close-circle" size="16" />
        </button>
      </div>
      <div
        v-if="searchFocused && searchQuery.trim()"
        class="search-results">
        <button
          v-for="result in searchResults"
          :key="`${result.section}|${result.subview || ''}|${result.title}`"
          type="button"
          class="sr"
          @mousedown.prevent="selectSearchResult(result)">
          <span class="badge blue nodot">{{ result.category }}</span>
          <span class="st">{{ result.title }}</span>
        </button>
        <div v-if="!searchResults.length" class="empty">没有找到相关设置</div>
      </div>
    </div>
    <!-- 3.9.12：手机端主页签改用 AppleSegmentedControl（与二级页签
      .segbar 同一套组件，115STRM 同款：≤960px 左栏变顶部横条，纵向
      导航隐藏、改用分段器做主页签；同一数据源 navItems、同一
      activeTab 状态，桌面端仍走下面纵向 .nav）。徽标计数口径不动
      （sectionBadge：基础设置“开/关”，其余“N 开”，未就绪不渲染）。
      显隐只由 CSS 断点控制（.nav-seg 桌面隐藏、.nav 手机隐藏），
      不另用 JS 断点，避免与 960 断点漂移。 -->
    <AppleSegmentedControl
      ref="segRef"
      class="nav-seg"
      :model-value="activeTab"
      :items="segItems"
      @update:model-value="emit('nav-click', $event)" />
    <nav ref="navRef" class="nav" aria-label="配置导航">
      <button
        v-for="section in navItems"
        :key="section.value"
        type="button"
        class="nav-item"
        :class="{ active: activeTab === section.value }"
        @click="emit('nav-click', section.value, $event)">
        <span :class="['ni', navTone(section)]">
          <v-icon :icon="section.icon" size="15" />
        </span>
        <span class="nn">{{ section.title }}</span>
        <span
          v-if="sectionCountsReady[section.value]"
          class="nav-count">
          {{ sectionBadge(section) }}
        </span>
      </button>
    </nav>
  </aside>
</template>

<script setup>
import {computed, nextTick, onMounted, ref, watch} from "vue";
import AppleSegmentedControl from "../ui/AppleSegmentedControl.vue";

const props = defineProps({
  navGroups: { type: Array, default: () => [] },
  activeTab: { type: String, default: "" },
  isMobile: { type: Boolean, default: false },
  // 每 section 已开启的开关数（{ sectionValue: count }）。
  sectionCounts: { type: Object, default: () => ({}) },
  // 每 section 的 options 是否已加载完（{ sectionValue: bool }）；
  // 未就绪时不渲染计数徽标，避免 options 未加载完先给一个偏小的数。
  sectionCountsReady: { type: Object, default: () => ({}) },
  // 每 section 第一个开关的当前值（{ sectionValue: bool }），基础设置
  // 的徽章口径是“开/关”而不是“N 开”（原型 badgeMode onoff）。
  sectionFirstSwitch: { type: Object, default: () => ({}) },
  showSwitch: { type: Boolean, default: false },
  dirty: { type: Boolean, default: false },
  // 侧栏顶部 ⌘K 搜索框绑定的查询（与 Config.vue 的 searchQuery 同一个值）。
  searchQuery: { type: String, default: "" },
  // 搜索下拉结果（父级按 query 过滤，最多 9 条）：
  // { title, category, section, subview }。
  searchResults: { type: Array, default: () => [] },
})
const emit = defineEmits(["nav-click", "switch", "close", "back-to-overview", "update:searchQuery", "search-select"])

// 3.8.1：导航图标盒色调（复刻原型分组配色）——基础设置蓝 / 订阅同步蓝 /
// 网盘管理粉 / STRM生成蓝 / 其他功能琥珀 / 系统配置绿 / 常用设置蓝。
const NAV_TONES = {
  common: "g-blue",
  basic: "g-blue",
  "subscribe-sync": "g-blue",
  "drive-mgmt": "g-pink",
  "strm-gen": "g-blue",
  other: "g-amber",
  system: "g-green",
}
function navTone(section) {
  return NAV_TONES[section?.value] || "g-blue"
}

// 原型左栏是 6 个导航项平铺（组头不单行）：把 navGroups 平铺成一项列表。
const navItems = computed(() => {
  const items = []
  for (const group of props.navGroups || []) {
    for (const section of group.items || []) {
      if (section) items.push(section)
    }
  }
  return items
})

function sectionBadge(section) {
  if (section?.value === "basic") {
    return props.sectionFirstSwitch[section.value] ? "开" : "关"
  }
  return `${props.sectionCounts[section.value] || 0} 开`
}

// 3.9.12：手机端分段器的 items——与纵向导航同一数据源 navItems，
// 徽标口径与 sectionBadge 一致；未就绪的分组徽标为 null（分段器
// badge 为 null 时不渲染，与纵向导航 v-if 行为一致）。
const segItems = computed(() =>
  navItems.value.map((section) => ({
    value: section.value,
    title: section.title,
    badge: props.sectionCountsReady[section.value] ? sectionBadge(section) : null,
  })),
)

const sidebarSearchInputRef = ref(null)
const searchFocused = ref(false)

/** 3.7.5：⌘K 聚焦侧栏搜索框（Config.vue 的快捷键入口）。 */
function focusSearch() {
  try {
    sidebarSearchInputRef.value?.focus?.()
  } catch {}
}
defineExpose({ focusSearch })

function onSearchBlur() {
  // 失焦后留一点时间给下拉行的 mousedown，否则点按先于 blur 触发。
  setTimeout(() => {
    searchFocused.value = false
  }, 150)
}

function selectSearchResult(result) {
  searchFocused.value = false
  emit("search-select", result)
  emit("update:searchQuery", "")
}

/** 激活项若在可视区外就把它滚到行中央（原型同款；已可见时浏览器不动它）。 */
const navRef = ref(null)
function scrollActiveNavItemIntoView() {
  const container = navRef.value
  if (!container) return
  const active = container.querySelector(".nav-item.active")
  if (active) active.scrollIntoView({behavior: "smooth", inline: "center", block: "nearest"})
}

/** 3.9.12：手机端分段器的激活项若在横滑轨道外，同样滚到轨道中央
  （与纵向导航的 scrollActiveNavItemIntoView 同款；桌面端分段器
  display:none 时 querySelector 仍能取到元素，scrollIntoView 是空操作）。 */
const segRef = ref(null)
function scrollActiveSegItemIntoView() {
  const root = segRef.value?.$el
  if (!root) return
  const active = root.querySelector("button.active")
  if (active) active.scrollIntoView({behavior: "smooth", inline: "center", block: "nearest"})
}

watch(
  () => props.activeTab,
  () => nextTick(() => {
    scrollActiveNavItemIntoView()
    scrollActiveSegItemIntoView()
  }),
)
onMounted(() => nextTick(() => {
  scrollActiveNavItemIntoView()
  scrollActiveSegItemIntoView()
}))
</script>

<style scoped>
/* 原型 .sidebar / .search-box / .search-results / .nav / .nav-item /
   .ni / .nn / .nav-count 全部由 csx-prototype.css 给（含 ≤960px 横条断点）；
   这里只补原型没有的清除按钮与徽章内边距。 */
.search-clear {
  appearance: none;
  border: none;
  background: transparent;
  cursor: pointer;
  color: var(--text3);
  display: flex;
  align-items: center;
  padding: 0;
  flex: none;
}

.search-results .sr .badge {
  flex: none;
}

/* 3.9.9：窄屏横向导航——scrollIntoView 把激活项居中时，首尾标签不得贴
   着容器边被切：给滚动容器留出滚动边距（scrollIntoView 会遵守它），
   导航项本身也留一点滚动边距。只在 ≤960px 生效，桌面端不动。 */
@media (max-width: 960px) {
  .nav {
    scroll-padding-inline: 12px;
  }
  .nav-item {
    scroll-margin-inline: 4px;
  }
}

/* 3.9.12：手机端主页签分段器——桌面端隐藏（纵向 .nav 生效），≤960px
   显示分段器、隐藏纵向导航（与 115STRM 一致：同一数据源、同一
   activeTab，桌面纵向、手机分段器）。显隐只由 CSS 断点控制，不用
   JS 断点，避免与 isMobile 的 Vuetify 断点漂移。 */
.nav-seg {
  display: none;
}

@media (max-width: 960px) {
  .nav {
    display: none;
  }
  .nav-seg {
    display: inline-flex;
  }
}
</style>
