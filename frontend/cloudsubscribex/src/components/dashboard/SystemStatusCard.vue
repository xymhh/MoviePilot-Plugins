<!-- 3.7.0 首页重构：系统状态卡（115STRM DashboardStatusPanel 左半“系统状态”
  三行的 plain Vuetify 翻译：插件状态 / 网盘连接 / 任务状态）。
  CSX 没有 115STRM 的 get_status 端点，不新增接口，三行全部取已有数据：
  - 插件状态：仪表盘页本身由运行中的插件实例提供（MP 只挂载已启用插件的页面）；
  - 网盘连接：ui_options?scope=drive 的 account.connected（与 AccountCard 同源）；
  - 任务状态：/overview 的 runtime（进行中任务数 / 当前任务文案）。 -->
<template>
  <v-card variant="outlined">
    <v-card-item>
      <template #prepend>
        <v-avatar color="primary" variant="tonal" size="36">
          <v-icon icon="mdi-pulse" size="20" />
        </v-avatar>
      </template>
      <v-card-title class="text-subtitle-1">系统状态</v-card-title>
      <v-card-subtitle>插件 / 网盘 / 任务</v-card-subtitle>
    </v-card-item>
    <v-card-text class="pt-0">
      <v-list density="compact" class="pa-0">
        <v-list-item class="px-0">
          <template #prepend>
            <v-icon :color="pluginEnabled ? 'success' : 'grey'" icon="mdi-power" />
          </template>
          <v-list-item-title>插件状态</v-list-item-title>
          <template #append>
            <v-chip size="small" variant="tonal" :color="pluginEnabled ? 'success' : 'default'">
              {{ pluginEnabled ? "已启用" : "已禁用" }}
            </v-chip>
          </template>
        </v-list-item>
        <v-list-item class="px-0">
          <template #prepend>
            <v-icon :color="driveConnected ? 'success' : 'error'" icon="mdi-cloud-check-outline" />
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
            <v-icon :color="taskActive ? 'warning' : 'success'" icon="mdi-play-circle-outline" />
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
  pluginEnabled: {type: Boolean, default: true},
  driveConnected: {type: Boolean, default: false},
  driveName: {type: String, default: ""},
  taskActive: {type: Boolean, default: false},
  taskText: {type: String, default: ""},
  loading: {type: Boolean, default: false},
});
</script>
