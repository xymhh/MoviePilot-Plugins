<template>
  <!-- 3.3.0 阶段 0：删自研设计系统——去 .csx-page-host/.csx-window/.csx-aurora
    窗壳与光晕，改成 plain v-container；分流逻辑不变（channels → ChannelManager，
    其余 → PluginWorkbench），不改路由、不改导航。 -->
  <v-container fluid :class="['app-page-root', { 'is-host-dialog-page': isHostDialogPage }]">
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
  </v-container>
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
useCsxHostTheme(channelsScopeRef);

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

// 宿主弹窗模式：手机端宿主弹窗盖住自己的底部导航，页面需按整屏高度铺满。
const isHostDialogPage = computed(() => typeof props.onClose === "function");
</script>

<style scoped>
/* 3.3.0：只留高度约束（让 PluginWorkbench 的 height:100% 与 Bento 滚动区
   有据可依），不锁 overflow、不做装饰。 */
.app-page-root {
  height: calc(100dvh - 64px);
  max-height: calc(100dvh - 64px);
  min-height: 0;
  padding: 0;
}

.app-page-root.is-host-dialog-page {
  height: 100dvh;
  max-height: 100dvh;
}
</style>
