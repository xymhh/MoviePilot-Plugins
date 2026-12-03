<template>
  <!-- #46 三插件整合：从 Lite 移植。频道监控是运行态工作列表，与渠道配置不是同一意图，
    独立成页（navKey tgmonitor）；实现就是 TgMonitor 本身。入口挂载见 AppPage.vue
    的 tgmonitor 分流与挂载契约（渠道管理页工具栏按钮调 navKey 'tgmonitor'）。 -->
  <TgMonitor :api="api" :active="true" :plugin-id="pluginId" :host-sdk="props.hostSdk" />
</template>

<script setup>
// 3.8.1：复刻主题进联邦图（见 src/theme.js；main.js 只覆盖本地预览）。
import "../theme.js";
import TgMonitor from "./TgMonitor.vue";

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  navKey: { type: String, default: "tgmonitor" },
  // MoviePilot 宿主以全屏弹窗打开插件页时传入；独立页面路由不传。
  onClose: { type: Function, default: null },
  // 3.8.5：宿主把官方 SDK v1 经 :host-sdk 传给联邦入口组件（见
  // PluginHostProps.hostSdk），往下传给 TgMonitor；主题同步改走
  // SDK 的 environment 能力。
  hostSdk: { type: Object, default: null },
});

const api = props.api;
const pluginId = props.pluginId;
const navKey = props.navKey;
const onClose = props.onClose;
</script>
