<!-- 3.9.10：解锁确认弹窗改原型自研弹层（Teleport + .overlay/.sheet，
  与 ConfirmDialog 同款；v-dialog/v-card 外壳已删，打开/关闭仍是
  modelValue + update:modelValue，props/emits 不变；解锁中 persistent
  语义保留：遮罩点击与关闭按钮在 unlocking 时不关闭）。
  错误提示改原型 .banner.error，按钮改原型 .btn（取消 ghost / 确认解锁 primary）。 -->
<template>
  <Teleport to="body">
    <div
      v-if="modelValue"
      class="overlay csx-scope"
      :data-csx-theme="themeMode"
      @click.self="!unlocking && emit('update:modelValue', false)">
      <div class="sheet unlock-sheet" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <v-icon icon="mdi-lock-open-outline" size="18" />
          <h3>解锁资源</h3>
        </div>
        <div class="sheet-body">
          <p>
            <template v-if="Number(unlockItem?.unlock_points || 0) > 0">
              确认消耗
              {{ Number(unlockItem?.unlock_points || 0) }} 积分解锁此资源？
            </template>
            <template v-else>此资源免费，确认获取资源链接？</template>
          </p>
          <div class="unlock-title" :title="unlockItem?.title || ''">
            {{ unlockItem?.title || "未命名资源" }}
          </div>
          <div v-if="unlockError" class="banner error flat">
            <v-icon icon="mdi-alert-circle-outline" size="16" />
            <span>{{ unlockError }}</span>
          </div>
        </div>
        <div class="sheet-foot">
          <span class="spacer" />
          <button type="button" class="btn ghost" :disabled="unlocking" @click="emit('update:modelValue', false)">取消</button>
          <button
            type="button"
            class="btn primary"
            :disabled="unlocking"
            @click="emit('confirm-unlock')">
            {{ unlocking ? "解锁中…" : "确认解锁" }}
          </button>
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
  unlockItem: { type: Object, default: null },
  unlocking: { type: Boolean, default: false },
  unlockError: { type: String, default: "" },
})
const emit = defineEmits(["update:modelValue", "confirm-unlock"])
</script>

<style scoped>
/* 3.9.10：旧 v-dialog max-width="440" 的等宽（原型 .sheet 默认 560）。 */
.unlock-sheet {
  width: min(440px, 100%);
}

.sheet-foot .spacer {
  flex: 1;
}

.unlock-title {
  font-size: 0.85rem;
  color: var(--text2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
