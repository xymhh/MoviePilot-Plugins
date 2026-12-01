<template>
  <!-- 1.13.2：渠道页只留渠道管理。频道监控独立成主侧栏导航，
    签到状态只留 MP 首页 widget——三者不再摞在一个滚动页里。
    3.1.8 UI 重设计：与 AppPage.vue 同款 .csx-page-host > .csx-window 窗壳
    （顶部蓝粉光晕），主题由 useThemeAdapter 同步宿主 html[data-theme]。 -->
  <div ref="pageHostRef" class="csx-page-host">
    <div class="csx-window">
      <div class="csx-aurora" aria-hidden="true" />
      <div class="cloud-channels-page">
        <ChannelManager :api="api" :plugin-id="pluginId" :active="true" />
      </div>
    </div>
  </div>
</template>

<script setup>
import {ref} from "vue";
// 3.1.8：见 AppPage.vue——设计系统 CSS 由联邦暴露入口自己 import。
import "../styles/csx-theme.css";
import ChannelManager from "./dashboard/ChannelManager.vue";
import {useThemeAdapter} from "../composables/useThemeAdapter.js";

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  navKey: { type: String, default: "channels" },
  onClose: { type: Function, default: null },
});

const api = props.api;
const pluginId = props.pluginId;

const pageHostRef = ref(null);
useThemeAdapter(pageHostRef);
</script>

<style scoped>
.cloud-channels-page {
  display: flex;
  flex-direction: column;
  min-height: 0;
  flex: 1 1 auto;
  height: 100%;
  overflow-y: auto;
}
</style>
