<!-- 3.7.0 首页重构：系统状态卡（115STRM DashboardStatusPanel 左半“系统状态”
  三行的 plain Vuetify 翻译：插件状态 / 网盘连接 / 任务状态）。
  CSX 没有 115STRM 的 get_status 端点，不新增接口，三行全部取已有数据：
  - 插件状态：仪表盘页本身由运行中的插件实例提供（MP 只挂载已启用插件的页面）；
  - 网盘连接：ui_options?scope=drive 的 account.connected（与 AccountCard 同源）；
  - 任务状态：/overview 的 runtime（进行中任务数 / 当前任务文案）。
  3.7.4：按 115STRM 视觉对照精简（D04/D05/D07/D08/D13/D14/D15/D18/D19/D24）
  ——卡头去 tonal 气泡改 18px 裸图标、删副文、标题 14px/600、卡头下
  hairline + 淡 tint 底、卡片圆角统一 12px；状态行图标显式 18px、行高
  44px、行间 hairline、行标签 14px；禁用态图标与 chip 统一 grey。 -->
<template>
  <v-card variant="outlined" class="csx-card">
    <v-card-item class="csx-card-head">
      <template #prepend>
        <v-icon icon="mdi-pulse" size="18" color="primary" />
      </template>
      <v-card-title class="csx-card-title">系统状态</v-card-title>
    </v-card-item>
    <v-card-text class="pt-0">
      <v-list class="pa-0 status-list">
        <v-list-item class="px-0">
          <template #prepend>
            <v-icon :color="pluginEnabled ? 'success' : 'grey'" icon="mdi-power" size="18" />
          </template>
          <v-list-item-title>插件状态</v-list-item-title>
          <template #append>
            <v-chip size="small" variant="tonal" :color="pluginEnabled ? 'success' : 'grey'">
              {{ pluginEnabled ? "已启用" : "已禁用" }}
            </v-chip>
          </template>
        </v-list-item>
        <v-list-item class="px-0">
          <template #prepend>
            <v-icon :color="driveConnected ? 'success' : 'error'" icon="mdi-cloud-check-outline" size="18" />
          </template>
          <v-list-item-title>网盘连接</v-list-item-title>
          <v-list-item-subtitle v-if="driveName">{{ driveName }}</v-list-item-subtitle>
          <template #append>
            <v-chip size="small" variant="tonal" :color="driveConnected ? 'success' : 'error'">
              {{ loading ? "加载中" : driveConnected ? "已连接" : "未连接" }}
            </v-chip>
          </template>
        </v-list-item>
        <v-list-item class="px-0">
          <template #prepend>
            <v-icon :color="taskActive ? 'warning' : 'success'" icon="mdi-play-circle-outline" size="18" />
          </template>
          <v-list-item-title>任务状态</v-list-item-title>
          <v-list-item-subtitle v-if="taskText" class="text-truncate">{{ taskText }}</v-list-item-subtitle>
          <template #append>
            <v-chip size="small" variant="tonal" :color="taskActive ? 'warning' : 'success'">
              {{ taskActive ? "运行中" : "空闲" }}
            </v-chip>
          </template>
        </v-list-item>
      </v-list>
    </v-card-text>
  </v-card>
</template>

<script setup>
defineProps({
  pluginEnabled: { type: Boolean, default: true },
  driveConnected: { type: Boolean, default: false },
  driveName: { type: String, default: "" },
  taskActive: { type: Boolean, default: false },
  taskText: { type: String, default: "" },
  loading: { type: Boolean, default: false },
})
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

/* 3.7.4：状态行统一 44px、行间 hairline；行标签 14px、副文 12px。 */
.status-list :deep(.v-list-item) {
  min-height: 44px;
}

.status-list :deep(.v-list-item + .v-list-item) {
  border-top: 1px solid rgba(var(--v-border-color), 0.12);
}

.status-list :deep(.v-list-item-title) {
  font-size: 14px;
}

.status-list :deep(.v-list-item-subtitle) {
  font-size: 12px;
}
</style>
