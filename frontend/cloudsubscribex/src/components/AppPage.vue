<template>
  <!-- 3.1.5：插件主入口只剩渠道管理——失败记录页已删，
    主入口改成渲染渠道管理页（与 AppPageChannels 同款内容）。 -->
  <div class="cloud-channels-page">
    <ChannelManager :api="api" :plugin-id="pluginId" :active="true" />
  </div>
</template>

<script setup>
import ChannelManager from "./dashboard/ChannelManager.vue";

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  navKey: { type: String, default: "main" },
  // MoviePilot 宿主以全屏弹窗打开插件页时传入；独立页面路由不传。
  onClose: { type: Function, default: null },
});

const api = props.api;
const pluginId = props.pluginId;
</script>

<style scoped>
.cloud-channels-page {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
  overflow-y: auto;
}
</style>
