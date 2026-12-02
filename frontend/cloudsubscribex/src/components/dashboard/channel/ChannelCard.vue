<template>
  <!-- 3.5.2：卡片自研 Bento 双层结构（.csx-bezel + .csx-bezel-core）与自研
    pill 徽标 .csx-badge 已删，改回上游 plain v-card + Vuetify v-chip
    （tonal）；卡片内全部字段与操作保留。类型色直接用 Vuetify 色名，
    default/grey/disabled 不是 Vuetify 色名，不传 color 走默认样式。 -->
  <v-card variant="outlined" class="channel-card">
    <v-card-item class="pb-1">
      <template #prepend>
        <v-checkbox-btn
          :model-value="selected"
          density="compact"
          hide-details
          @update:model-value="emit('toggle-select', item.id, $event)"
        />
      </template>
      <v-card-title class="channel-title" :title="item.name" @click="emit('open-detail', item)">
        {{ item.name }}
      </v-card-title>
      <template #append>
        <v-chip size="small" variant="tonal" :color="chipColor(typeColor(item.type))">
          {{ typeLabel(item.type) }}
        </v-chip>
      </template>
    </v-card-item>
    <v-card-text class="py-1 channel-body" @click="emit('open-detail', item)">
      <div class="text-caption text-truncate">{{ channelLine(item) }}</div>
      <div class="text-caption text-medium-emphasis">优先级 {{ item.priority }}</div>
    </v-card-text>
    <v-card-text class="py-1">
      <div class="d-flex flex-wrap ga-1">
        <v-chip size="small" variant="tonal" :color="item.enabled ? 'success' : undefined">
          {{ item.enabled ? "已启用" : "已停用" }}
        </v-chip>
        <v-chip size="small" variant="tonal" prepend-icon="mdi-clock-outline">
          {{ relativeTime(item.stats?.last_scan) }}
        </v-chip>
        <v-chip size="small" variant="tonal" color="pink">
          命中&nbsp;{{ item.stats?.hits || 0 }}
        </v-chip>
        <v-chip
          v-if="item.stats?.last_error"
          size="small"
          variant="tonal"
          color="error"
          :title="item.stats.last_error"
        >
          异常
        </v-chip>
      </div>
    </v-card-text>
    <v-card-actions class="pt-0 channel-actions">
      <v-switch
        :model-value="item.enabled"
        density="compact"
        hide-details
        color="success"
        class="channel-switch"
        @update:model-value="emit('set-enabled', item, $event)"
      />
      <v-spacer />
      <v-btn
        icon="mdi-access-point"
        size="small"
        variant="text"
        title="测试"
        :loading="testing"
        @click="emit('test', item)"
      />
      <v-btn
        icon="mdi-radar"
        size="small"
        variant="text"
        title="立即扫描"
        :disabled="item.type !== 'tg_channel'"
        :loading="scanning"
        @click="emit('scan', item)"
      />
      <v-btn icon="mdi-pencil" size="small" variant="text" title="编辑" @click="emit('edit', item)" />
      <v-btn
        icon="mdi-delete"
        size="small"
        variant="text"
        color="error"
        title="删除"
        @click="emit('delete', item)"
      />
    </v-card-actions>
  </v-card>
</template>

<script setup>
const props = defineProps({
  item: { type: Object, required: true },
  selected: { type: Boolean, default: false },
  testing: { type: Boolean, default: false },
  scanning: { type: Boolean, default: false },
  typeLabel: { type: Function, required: true },
  typeColor: { type: Function, required: true },
  channelLine: { type: Function, required: true },
  relativeTime: { type: Function, required: true },
})
const emit = defineEmits(["toggle-select", "set-enabled", "test", "scan", "edit", "delete", "open-detail"])

/** Vuetify 色名 → v-chip 颜色：default/grey/disabled 不是 Vuetify 色名，不传 color 走默认样式。 */
function chipColor(color) {
  const name = String(color || "").toLowerCase()
  if (name === "default" || name === "grey" || name === "disabled") return undefined
  return color
}
</script>

<style scoped>
.channel-card {
  min-height: 150px;
  height: 100%;
}

.channel-title {
  font-size: 14px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  cursor: pointer;
}

.channel-body {
  cursor: pointer;
}

.channel-switch {
  flex: 0 0 auto;
}

/* v1.29.2：底部图标按钮默认只有 28px 左右，手机上难准确点中；触摸目标
   放到 44px（v-btn 的 height 由尺寸类定，用 min-height/min-width 兜底）。 */
.channel-actions :deep(.v-btn) {
  min-width: 44px;
  min-height: 44px;
}

</style>
