<template>
  <!-- AppPage 入口：裸路由（/#/plugin-app/P115StrmHelperX）整页仪表盘，
    与 Page.vue 同一组件。单独成文件，不直接复用 Page.vue 路径——
    联邦构建会把两个指向同一模块的暴露合并成未替换的占位符
    r("${__federation_expose_./AppPage}")，运行时 import 失败（3.1.4 实测）。 -->
  <Page v-bind="$attrs" />
</template>

<script>
export default {
  inheritAttrs: false,
};
</script>

<script setup>
import Page from './Page.vue';
</script>
