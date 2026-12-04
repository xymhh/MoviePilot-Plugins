<!-- 3.9.8：解锁确认弹窗按复刻原型 .sheet 样式重做（.sheet-head 渐变头 +
  .sheet-body + .sheet-foot 玻璃底；v-dialog 外壳与挂载行为不变）：
  错误提示改原型 .banner.error，按钮改原型 .btn（取消 ghost / 确认解锁 primary）。 -->
<template>
    <v-dialog :model-value="modelValue" max-width="440" :persistent="unlocking" @update:model-value="emit('update:modelValue', $event)" :content-class="dialogContentClass">
      <v-card>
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
      </v-card>
    </v-dialog>
</template>

<script setup>
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"
const { dialogContentClass } = useCsxHostTheme()
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  unlockItem: { type: Object, default: null },
  unlocking: { type: Boolean, default: false },
  unlockError: { type: String, default: "" },
})
const emit = defineEmits(["update:modelValue", "confirm-unlock"])
</script>

<style scoped>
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
