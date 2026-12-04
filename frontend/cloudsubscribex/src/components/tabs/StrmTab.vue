<!-- 3.9.8：STRM 生成页签——复刻原型 STRM 生成页（S8）与分享清理
  独立子页（S9）。分享清理两组（ShareCleanupSection）+ STRM 生成
  配置（TabConfigSection），标题行用原型 .sgroup-head。
  props/emits 不变；清理扫描/执行经 ShareStrmCleaner 的真实接口。 -->
<template>
  <div class="tab-pane strm-tab csx-scope">
    <section aria-label="分享 STRM 失效清理">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 6.5h15M9 6V4.5A1.5 1.5 0 0 1 10.5 3h3A1.5 1.5 0 0 1 15 4.5V6M6.5 6.5l1 13h9l1-13" /></svg></span>
        <h3>分享 STRM 失效清理</h3>
        <span class="gsub">源分享失效后同步清理对应 STRM</span>
      </div>
      <ShareCleanupSection
        :api="api"
        :plugin-id="pluginId"
        :config="config"
        @scan-cleanup="cleanerRef?.runScan()"
        @execute-cleanup="cleanerRef?.runExecute()">
        <ShareStrmCleaner ref="cleanerRef" :api="api" :plugin-id="pluginId" />
      </ShareCleanupSection>
    </section>

    <section aria-label="STRM生成配置">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3" /><path d="M4 9h16M4 15h16M9 4v16M15 4v16" /></svg></span>
        <h3>STRM 生成配置</h3>
        <span class="gsub">转存后生成 STRM · 增量补齐 · 全量校准</span>
      </div>
      <TabConfigSection
        :api="api"
        :section="section"
        :config="config"
        :options="options"
        :dirty="dirty"
        :saving="saving"
        @save="emit('save')" />
    </section>
  </div>
</template>

<script setup>
import {ref} from "vue";
import ShareCleanupSection from "../config/ShareCleanupSection.vue";
import ShareStrmCleaner from "../dashboard/ShareStrmCleaner.vue";
import TabConfigSection from "./TabConfigSection.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  section: { type: Object, required: true },
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(["save"])

const cleanerRef = ref(null)
</script>

<style scoped>
.strm-tab section + section {
  margin-top: 22px;
}
</style>
