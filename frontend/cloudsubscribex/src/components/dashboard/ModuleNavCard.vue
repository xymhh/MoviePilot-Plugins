<!-- 3.7.0 首页重构：八格导航卡（115STRM 首页“功能配置概览”8 tile 的
  plain Vuetify 翻译，8 格 = CSX 七模块 + 签到服务）。每 tile 是可点击的 v-card，
  点按跳到对应页签（经 sessionStorage 指名首屏页签，见 DashboardPage.goTab）
  或渠道管理直达路由；启用状态由父组件从已有状态传入（七模块开关计数，
  本组件不拉接口）。
  网格：桌面 auto-fill minmax(195px,1fr)、≤599px 2 列、≤370px 1 列。
  3.7.4：按 115STRM 视觉对照精简（D04/D07/D08/D11/D14/D18）——卡头去
  36px tonal 气泡改 18px 裸图标、删副文、卡头下 hairline + 淡 tint 底、
  标题 14px/600、tile 改 gap 9px / padding 10px 12px / min-height 44px、
  卡片圆角统一 12px（与设置组卡片一致）、hover 只换描边色。
  3.7.5：卡头按 115STRM 首页截图改“功能配置概览”+“已启用 n / 7”
  chip（n 由父组件按 Config.vue sectionSwitchCounts 同一口径数出，
  未就绪时不渲染）；tile 本身不动（图标 + 名称 + 计数 chip，点按进
  对应页签独立视图）。
  3.7.6：tile 去全部数字徽标（Howard 手机验 3.7.5：数字徽标很丑），只
  展示启用状态——图标 + 名称 + 已启用/未启用（三段式，同一高度与内边距；
  名称字数不一不改名，靠统一样式解决）。启用口径由父组件按单模块开关
  计数下发（enabled 布尔）；未就绪时 enabled 为 null，本组件渲染中性
  占位 "—"（不跳布局），不先给一个错误的"未启用"。卡内 v-card-text 的
  padding 写死在 scoped 样式里（见 .module-nav-card-body），不再靠宿主
  默认 16px（生产构建不带 vuetify/styles，见 DashboardPage 根因注释）。 -->
<template>
  <v-card variant="outlined" class="csx-card">
    <v-card-item class="csx-card-head">
      <template #prepend>
        <v-icon icon="mdi-view-grid-outline" size="18" color="primary" />
      </template>
      <v-card-title class="csx-card-title">功能配置概览</v-card-title>
      <template #append>
        <v-chip v-if="enabledCount !== null && enabledCount !== undefined" size="small" variant="tonal" color="default">
          已启用 {{ enabledCount }} / {{ items.length }}
        </v-chip>
      </template>
    </v-card-item>
    <v-card-text class="module-nav-card-body">
      <div class="module-nav-grid">
        <v-card
          v-for="item in items"
          :key="item.value"
          :href="item.href"
          variant="outlined"
          class="module-nav-tile"
          @click="emit('navigate', item.value)">
          <v-icon :icon="item.icon" color="primary" size="18" class="flex-shrink-0" />
          <span class="module-nav-tile-title font-weight-medium">{{ item.title }}</span>
          <!-- 3.7.6：只展示启用状态（图标 + 名称 + 状态三段式），数字徽标
            已删；未就绪（enabled 为 null）时渲染中性占位 "—"，不跳布局。 -->
          <span :class="['module-nav-tile-status', 'flex-shrink-0', statusClass(item.enabled)]">
            {{ statusText(item.enabled) }}
          </span>
        </v-card>
      </div>
    </v-card-text>
  </v-card>
</template>

<script setup>
defineProps({
  // [{value, title, icon, href, enabled}]，enabled 为该模块是否已启用
  //（父组件按单模块开关计数下发：页签分组里至少一个开关开即 true；
  // 未就绪时为 null，本组件渲染中性占位，不先给错误的"未启用"）。
  items: { type: Array, default: () => [] },
  // 3.7.5：已启用模块数（null/undefined 时不渲染 chip，见 DashboardPage.enabledModuleCount）。
  enabledCount: { type: Number, default: null },
})
const emit = defineEmits(["navigate"])

// 3.7.6：tile 状态文案与样式。未就绪（null/undefined）是中性占位 "—"，
// 不是"未启用"——数据没到之前不渲染一个错误的否定状态。
function statusText(enabled) {
  if (enabled === null || enabled === undefined) return "—"
  return enabled ? "已启用" : "未启用"
}

function statusClass(enabled) {
  if (enabled === null || enabled === undefined) return "module-nav-tile-status--pending"
  return enabled ? "module-nav-tile-status--on" : "module-nav-tile-status--off"
}
</script>

<style scoped>
/* 3.7.4：首页统一卡片——outlined 一种样式、圆角 12px（与设置组卡片
   一致）、零阴影；卡头 hairline + 淡 tint 底；标题 14px/600（与设置组
   .group-title 同档）。 */
.csx-card {
  border-radius: 12px;
}

.csx-card-head {
  border-bottom: 1px solid rgba(var(--v-border-color), 0.12);
  background: linear-gradient(90deg, rgba(var(--v-theme-primary), 0.06), rgba(var(--v-theme-primary), 0.02));
}

.csx-card-title {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
}

.module-nav-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(195px, 1fr));
  gap: 9px;
}

.module-nav-tile {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 44px;
  padding: 10px 12px;
  border-radius: 12px;
}

.module-nav-tile:hover {
  border-color: rgba(var(--v-theme-primary), 0.4);
}

.module-nav-tile-title {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  /* 3.7.6：名称字号写死 14px（此前靠宿主 text-body-2 工具类），与状态
     字 12px 拉开一档；名称字数不一不改名，靠三段式统一样式解决。 */
  font-size: 14px;
}

/* 3.7.6：tile 状态段——12px/500 纯文字，不再是计数 chip；已启用绿、
   未启用灰、未就绪中性占位（三种都是状态表达，不引入新颜色）。 */
.module-nav-tile-status {
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}

.module-nav-tile-status--on {
  color: rgb(var(--v-theme-success));
}

.module-nav-tile-status--off {
  color: rgba(var(--v-theme-on-surface), 0.6);
}

.module-nav-tile-status--pending {
  color: rgba(var(--v-theme-on-surface), 0.38);
}

/* 3.7.6：卡内 body 的 padding 写死 16px，不再靠宿主 v-card-text 默认
   16px（生产构建不带 vuetify/styles，见 DashboardPage 根因注释）。 */
.module-nav-card-body {
  padding: 16px;
}

@media (max-width: 599px) {
  .module-nav-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 7px;
  }

  .module-nav-tile {
    min-height: 44px;
    padding: 9px 10px;
  }

  .module-nav-card-body {
    padding: 12px;
  }
}

@media (max-width: 370px) {
  .module-nav-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
