<!-- 3.7.0 首页重构：七模块导航卡（115STRM 首页“功能配置概览”8 tile 的
  plain Vuetify 翻译，7 项即 CSX 七模块）。每 tile 是可点击的 v-card，
  点按跳到对应页签（经 sessionStorage 指名首屏页签，见 DashboardPage.goTab）
  或渠道管理直达路由；计数由父组件从已有状态传入（channels/summary、
  /overview runtime、最近转存），本组件不拉接口。
  网格：桌面 auto-fill minmax(195px,1fr)、≤599px 2 列、≤370px 1 列。
  3.7.4：按 115STRM 视觉对照精简（D04/D07/D08/D11/D14/D18）——卡头去
  36px tonal 气泡改 18px 裸图标、删副文、卡头下 hairline + 淡 tint 底、
  标题 14px/600、tile 改 gap 9px / padding 10px 12px / min-height 44px、
  卡片圆角统一 12px（与设置组卡片一致）、hover 只换描边色。
  3.7.5：卡头按 115STRM 首页截图改“功能配置概览”+“已启用 n / 7”
  chip（n 由父组件按 Config.vue sectionSwitchCounts 同一口径数出，
  未就绪时不渲染）；tile 本身不动（图标 + 名称 + 计数 chip，点按进
  对应页签独立视图）。 -->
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
    <v-card-text>
      <div class="module-nav-grid">
        <v-card
          v-for="item in items"
          :key="item.value"
          :href="item.href"
          variant="outlined"
          class="module-nav-tile"
          @click="emit('navigate', item.value)">
          <v-icon :icon="item.icon" color="primary" size="18" class="flex-shrink-0" />
          <span class="module-nav-tile-title text-body-2 font-weight-medium">{{ item.title }}</span>
          <v-chip
            v-if="item.countText !== undefined && item.countText !== null && item.countText !== ''"
            size="small"
            variant="tonal"
            :color="item.countColor || 'default'"
            class="flex-shrink-0">
            {{ item.countText }}
          </v-chip>
        </v-card>
      </div>
    </v-card-text>
  </v-card>
</template>

<script setup>
defineProps({
  // [{value, title, icon, href, countText, countColor}]，countText 为空时不渲染 chip。
  items: { type: Array, default: () => [] },
  // 3.7.5：已启用模块数（null/undefined 时不渲染 chip，见 DashboardPage.enabledModuleCount）。
  enabledCount: { type: Number, default: null },
})
const emit = defineEmits(["navigate"])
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
}

@media (max-width: 370px) {
  .module-nav-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
