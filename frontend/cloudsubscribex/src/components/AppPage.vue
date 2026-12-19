<template>
  <!-- 3.9.8：分流逻辑不变（channels → ChannelManager，其余 →
  PluginWorkbench），不改路由、不改导航。v-container 已换成普通 div
  （宿主 Vuetify 容器样式在生产构建里不可靠，3.7.3 已有教训；高度
  约束仍由本文件 scoped 样式给）。 -->
  <div :class="['app-page-root', 'csx-scope', { 'is-host-dialog-page': isHostDialogPage }]">
    <!-- 3.8.2：渠道管理无 CsxWindow 壳，在此包一层主题作用域并同步宿主
      主题，否则整页拿宿主 Vuetify 主题色；渠道组件本身保持上游 plain，
      作用域只由挂载壳提供（见 test_csx_channels_upstream_3_5_2）。 -->
    <div v-if="navKey === 'channels'" ref="channelsScopeRef" class="csx-scope">
      <ChannelManager
        v-if="navKey === 'channels'"
        :api="api"
        :plugin-id="pluginId"
        :active="true"
      />
    </div>
    <!-- #46 tg：频道监控页（navKey=tgmonitor，与 channels 分流并列；入口按钮在
      渠道管理页工具栏，href 直达 #/plugin-app/CloudSubscribeX/tgmonitor）。 -->
    <AppPageTgMonitor
      v-else-if="navKey === 'tgmonitor'"
      :api="api"
      :plugin-id="pluginId"
      :nav-key="navKey"
      :on-close="onClose"
    />
    <PluginWorkbench
      v-else
      :api="api"
      :plugin-id="pluginId"
      :nav-key="navKey"
      :on-close="onClose"
    />
  </div>
</template>

<script setup>
import {computed, ref} from "vue";
// 3.8.1：复刻主题进联邦图（见 src/theme.js；main.js 只覆盖本地预览）。
import "../theme.js";
import { useCsxHostTheme } from "../composables/useCsxHostTheme.js";
import AppPageTgMonitor from "./AppPageTgMonitor.vue";
import ChannelManager from "./dashboard/ChannelManager.vue";
import PluginWorkbench from "./PluginWorkbench.vue";

// 3.8.2：渠道分支的作用域根（见模板注释）。
const channelsScopeRef = ref(null);

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  navKey: { type: String, default: "main" },
  // MoviePilot 宿主以全屏弹窗打开插件页时传入；独立页面路由不传。
  onClose: { type: Function, default: null },
  // 3.8.5：宿主把官方 SDK v1 经 :host-sdk 传给联邦入口组件（见
  // PluginHostProps.hostSdk）；不声明 prop 就收不到，主题同步改走
  // SDK 的 environment 能力，不再反推宿主实现。
  hostSdk: { type: Object, default: null },
});

// 3.8.5：显式 hostSdk 优先于 inject('moviepilot:sdk')。
useCsxHostTheme(channelsScopeRef, props.hostSdk);

const api = props.api;
const pluginId = props.pluginId;
const navKey = props.navKey;
const onClose = props.onClose;

// 宿主弹窗模式：手机端宿主弹窗盖住自己的底部导航，页面需按整屏高度铺满。
const isHostDialogPage = computed(() => typeof props.onClose === "function");
</script>

<style scoped>
/* 宿主 dialog 的内容盒高度不可靠，不能让根节点依赖 height:100% 链。
   用视口明确高度作为兜底：减去宿主 chrome 后约为 92% 视口；即使
   宿主只给出几像素的父高度，根节点也不会随之塌陷。 */
.app-page-root {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: calc(100dvh - 56px);
  min-height: 92dvh;
  max-height: 100dvh;
  max-width: 100%;
  min-width: 0;
  overflow: hidden;
  padding: 0;
}

.app-page-root > .cloud-app-page {
  flex: 1 1 0;
  min-width: 0;
  min-height: 0;
}

/* 移动端插件根直接覆盖整个动态视口，不扣宿主顶栏高度。 */
@media (max-width: 960px) {
  .app-page-root {
    height: 100dvh;
    min-height: 100dvh;
    max-height: 100dvh;
  }
}
</style>
