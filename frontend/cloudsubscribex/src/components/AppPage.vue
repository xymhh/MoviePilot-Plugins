<template>
  <!-- v1.23.0：总览模式已删，插件主页直接进失败记录页（默认只看失败）；实现见 PluginWorkbench。
    3.1.7：宿主按 nav_key 先试 ./AppPage{Channels} 再回退 ./AppPage；真机上回退到
    AppPage 时也必须按 navKey 分流，否则渠道路由会显示首页。navKey=channels
    时渲染渠道管理，其余（main/缺省）渲染失败记录首页。 -->
  <ChannelManager
    v-if="navKey === 'channels'"
    :api="api"
    :plugin-id="pluginId"
    :active="true"
  />
  <PluginWorkbench
    v-else
    :api="api"
    :plugin-id="pluginId"
    :nav-key="navKey"
    :on-close="onClose"
  />
</template>

<script setup>
import ChannelManager from "./dashboard/ChannelManager.vue";
import PluginWorkbench from "./PluginWorkbench.vue";

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  navKey: { type: String, default: "main" },
  // MoviePilot 宿主以全屏弹窗打开插件页时传入；独立页面路由不传。
  onClose: { type: Function, default: null },
});

const api = props.api;
const pluginId = props.pluginId;
const navKey = props.navKey;
const onClose = props.onClose;
</script>
