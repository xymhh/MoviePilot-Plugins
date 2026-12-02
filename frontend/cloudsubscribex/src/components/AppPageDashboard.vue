<template>
  <!-- 网盘订阅仪表盘：侧栏唯一入口。内层是 DashboardPage（转存概览 + 频道监控状态 + 渠道摘要 + 快捷入口）。 -->
  <DashboardPage :api="api" :plugin-id="pluginId" />
</template>

<script setup>
import DashboardPage from "./dashboard/DashboardPage.vue";

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  navKey: { type: String, default: "dashboard" },
  onClose: { type: Function, default: null },
});

const api = props.api;
const pluginId = props.pluginId;
</script>
