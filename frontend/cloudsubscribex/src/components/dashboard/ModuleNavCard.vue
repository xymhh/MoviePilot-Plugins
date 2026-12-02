<!-- 3.7.0 首页重构：七模块导航卡（115STRM 首页“功能配置概览”8 tile 的
  plain Vuetify 翻译，7 项即 CSX 七模块）。每 tile 是可点击的 v-card，
  点按跳到对应页签（经 sessionStorage 指名首屏页签，见 DashboardPage.goTab）
  或渠道管理直达路由；计数由父组件从已有状态传入（channels/summary、
  /overview runtime、最近转存），本组件不拉接口。
  网格：桌面 auto-fill minmax(195px,1fr)、≤599px 2 列、≤370px 1 列；
  tile 最小高度 56px（触摸目标 ≥44px）。 -->
<template>
  <v-card variant="outlined">
    <v-card-item>
      <template #prepend>
        <v-avatar color="primary" variant="tonal" size="36">
          <v-icon icon="mdi-view-grid-outline" size="20" />
        </v-avatar>
      </template>
      <v-card-title class="text-subtitle-1">七个模块</v-card-title>
      <v-card-subtitle>点按进入对应页签或配置</v-card-subtitle>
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
          <v-icon :icon="item.icon" color="primary" size="22" class="flex-shrink-0" />
          <span class="module-nav-tile-title text-body-2 font-weight-medium">{{ item.title }}</span>
          <v-chip
            v-if="item.countText !== undefined && item.countText !== null && item.countText !== ''"
            size="x-small"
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
  items: {type: Array, default: () => []},
});
const emit = defineEmits(["navigate"]);
</script>

<style scoped>
.module-nav-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(195px, 1fr));
  gap: 12px;
}

.module-nav-tile {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 56px;
  padding: 12px 14px;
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
    gap: 8px;
  }

  .module-nav-tile {
    min-height: 52px;
    padding: 10px 12px;
  }
}

@media (max-width: 370px) {
  .module-nav-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
