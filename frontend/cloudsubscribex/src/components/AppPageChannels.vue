<template>
  <!-- 1.13.2：渠道页只留渠道管理。频道监控独立成主侧栏导航，
    签到状态只留 MP 首页 widget——三者不再摞在一个滚动页里。
    3.3.0 阶段 0：删自研设计系统——去 .csx-page-host/.csx-window 窗壳
    （顶部蓝粉光晕）与 useThemeAdapter，改成 plain v-container；
    渠道管理组件本身不动，直达地址 #/plugin-app/CloudSubscribeX/channels
    仍能打开。 -->
  <!-- 3.9.8：v-container → 普通 div（Vuetify 容器不再画这些页）。 -->
  <div class="app-page-channels-root">
    <!-- 3.8.2：渠道管理无 CsxWindow 壳，在此包一层主题作用域并同步宿主
      主题，否则整页拿宿主 Vuetify 主题色；渠道组件本身保持上游 plain，
      作用域只由挂载壳提供（见 test_csx_channels_upstream_3_5_2）。 -->
    <div ref="channelsScopeRef" class="cloud-channels-page csx-scope">
      <ChannelManager :api="api" :plugin-id="pluginId" :active="true" />
    </div>
  </div>
</template>

<script setup>
import { ref } from "vue";
// 3.8.1：复刻主题进联邦图（见 src/theme.js；main.js 只覆盖本地预览）。
import "../theme.js";
import { useCsxHostTheme } from "../composables/useCsxHostTheme.js";
import ChannelManager from "./dashboard/ChannelManager.vue";

// 3.8.2：渠道页的作用域根（见模板注释）。
const channelsScopeRef = ref(null);

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  navKey: { type: String, default: "channels" },
  onClose: { type: Function, default: null },
  // 3.8.5：宿主把官方 SDK v1 经 :host-sdk 传给联邦入口组件（见
  // PluginHostProps.hostSdk）；主题同步改走 SDK 的 environment 能力。
  hostSdk: { type: Object, default: null },
});

// 3.8.5：显式 hostSdk 优先于 inject('moviepilot:sdk')。
useCsxHostTheme(channelsScopeRef, props.hostSdk);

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
