<template>
  <!-- 1.13.2：渠道页只留渠道管理。频道监控独立成主侧栏导航，
    签到状态只留 MP 首页 widget——三者不再摞在一个滚动页里。
    3.3.0 阶段 0：删自研设计系统——去 .csx-page-host/.csx-window 窗壳
    （顶部蓝粉光晕）与 useThemeAdapter，改成 plain v-container；
    渠道管理组件本身不动，直达地址 #/plugin-app/CloudSubscribeX/channels
    仍能打开。 -->
  <v-container fluid class="app-page-channels-root">
    <div class="cloud-channels-page">
      <ChannelManager :api="api" :plugin-id="pluginId" :active="true" />
    </div>
  </v-container>
</template>

<script setup>
// 3.8.1：复刻主题进联邦图（见 src/theme.js；main.js 只覆盖本地预览）。
import "../theme.js";
import ChannelManager from "./dashboard/ChannelManager.vue";

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  navKey: { type: String, default: "channels" },
  onClose: { type: Function, default: null },
});

const api = props.api;
const pluginId = props.pluginId;
</script>

<style scoped>
/* 3.3.0：只留高度约束，不锁 overflow、不做装饰。 */
.app-page-channels-root {
  height: calc(100dvh - 64px);
  max-height: calc(100dvh - 64px);
  min-height: 0;
  padding: 0;
}

.cloud-channels-page {
  display: flex;
  flex-direction: column;
  min-height: 0;
  flex: 1 1 auto;
  height: 100%;
  overflow-y: auto;
}
</style>
