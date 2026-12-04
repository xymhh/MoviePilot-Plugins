<!-- 3.9.10：榜单测试弹窗改原型自研弹层（Teleport + .overlay/.sheet，
  与 ConfirmDialog/QrCodeDialog 同款；v-dialog/v-card 外壳已删，
  打开/关闭仍是 modelValue + update:modelValue，props/emits 不变）：
  错误/空提示改原型 .banner，榜单条目改原型 .rank 序号 + 行，关闭改 .btn ghost。 -->
<template>
  <Teleport to="body">
    <div
      v-if="modelValue"
      class="overlay csx-scope"
      :data-csx-theme="themeMode"
      @click.self="emit('update:modelValue', false)">
      <div class="sheet auto-subscribe-test-sheet" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <v-icon icon="mdi-flask-outline" size="18" />
          <h3>{{ providerName }}测试</h3>
          <button type="button" class="btn ghost icon" title="关闭" @click="emit('update:modelValue', false)">
            <v-icon icon="mdi-close" size="18" />
          </button>
        </div>
        <div class="sheet-body auto-subscribe-test-body">
          <div v-if="error" class="banner error flat">
            <v-icon icon="mdi-alert-circle-outline" size="16" />
            <span>{{ error }}</span>
          </div>
          <div v-if="loading" class="auto-subscribe-test-loading">
            <v-progress-circular indeterminate color="primary" size="36" />
            <span>正在抓取榜单示例</span>
          </div>
          <template v-else-if="result">
            <div class="auto-subscribe-test-message">{{ message }}</div>
            <div v-if="items.length" class="auto-subscribe-test-list">
              <div v-for="(item, index) in items" :key="`${item.title}-${index}`" class="auto-subscribe-test-item">
                <span class="rank">{{ index + 1 }}</span>
                <div class="auto-subscribe-test-item-main">
                  <div class="auto-subscribe-test-item-title">{{ item.title }}</div>
                  <div class="auto-subscribe-test-item-sub">
                    <span v-if="item.year">{{ item.year }}</span>
                    <span v-if="item.media_type">· {{ item.media_type === "tv" ? "电视剧" : "电影" }}</span>
                    <span v-if="item.season != null">· 第 {{ item.season }} 季</span>
                  </div>
                </div>
              </div>
            </div>
            <div v-else class="banner info flat">
              <v-icon icon="mdi-information-outline" size="16" />
              <span>榜单已连通，但没有示例数据。</span>
            </div>
          </template>
        </div>
        <div class="sheet-foot">
          <span class="spacer" />
          <button type="button" class="btn ghost" @click="emit('update:modelValue', false)">关闭</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"
const { themeMode } = useCsxHostTheme()
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  providerName: { type: String, default: "榜单" },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  result: { type: Object, default: null },
  message: { type: String, default: "测试完成" },
  items: { type: Array, default: () => [] },
})
const emit = defineEmits(["update:modelValue"])
</script>

<style scoped>
.auto-subscribe-test-sheet {
  max-height: min(620px, calc(100dvh - 48px));
}

.auto-subscribe-test-body {
  min-height: 0;
  overflow: hidden;
}

.sheet-foot .spacer {
  flex: 1;
}

.auto-subscribe-test-loading {
  min-height: 180px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 12px;
  font-size: 0.85rem;
}

.auto-subscribe-test-message {
  font-size: 0.85rem;
  margin-bottom: 8px;
}

.auto-subscribe-test-list {
  max-height: min(420px, 52dvh);
  overflow-y: auto;
  border: 1px solid var(--hair);
  border-radius: 12px;
}

.auto-subscribe-test-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 13px;
  border-top: 1px solid var(--hair2);
  font-size: 0.84rem;
}

.auto-subscribe-test-item:first-child {
  border-top: none;
}

.auto-subscribe-test-item .rank {
  width: 22px;
  height: 22px;
  border-radius: 7px;
  background: rgba(46, 184, 240, 0.14);
  color: var(--ink-blue);
  font-size: 0.72rem;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  flex: none;
}

.auto-subscribe-test-item-main {
  min-width: 0;
}

.auto-subscribe-test-item-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.auto-subscribe-test-item-sub {
  font-size: 0.76rem;
  color: var(--text2);
  margin-top: 1px;
}
</style>
