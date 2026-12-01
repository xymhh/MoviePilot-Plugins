<template>
  <!-- 3.1.8 UI 重设计：外层包 .csx-page-host > .csx-window（含顶部蓝粉光晕
    .csx-aurora）；分流逻辑不变（channels → ChannelManager，其余 →
    PluginWorkbench），不改路由、不改导航。主题由 useThemeAdapter 监听宿主
    html[data-theme] 后写 data-csx-theme / data-csx-transparent。 -->
  <div ref="pageHostRef" :class="['csx-page-host', { 'csx-host-dialog-page': isHostDialogPage }]">
    <div class="csx-window">
      <div class="csx-aurora" aria-hidden="true" />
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
    </div>
  </div>
</template>

<script setup>
import {computed, ref} from "vue";
// 3.1.8：设计系统 CSS 必须由联邦暴露入口自己 import——只写在 main.js 里
// 的话它只进 standalone 入口 chunk，宿主加载 ./AppPage 时不会拉取（同
// 115STRM 在 AppPageStart/Page 里重复 import apple-theme.css 的做法）。
import "../styles/csx-theme.css";
import ChannelManager from "./dashboard/ChannelManager.vue";
import PluginWorkbench from "./PluginWorkbench.vue";
import {useThemeAdapter} from "../composables/useThemeAdapter.js";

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

const pageHostRef = ref(null);
useThemeAdapter(pageHostRef);
</script>
