<template>
        <!-- 3.1.8：卡片改 Bento 式双层结构（外层 .csx-bezel + 内层 .csx-bezel-core，
          hover 边框变蓝）；卡片内全部字段与操作保留。类型/启用/扫描/命中/
          异常 chip 改成自研 pill 徽标 .csx-badge（Vuetify 色名 → 六色映射）。 -->
        <v-card variant="outlined" class="channel-card csx-bezel">
          <div class="csx-bezel-core">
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
              <span :class="['csx-badge', badgeVariant(typeColor(item.type))]">
                <span class="csx-badge-dot"></span>
                {{ typeLabel(item.type) }}
              </span>
            </template>
          </v-card-item>
          <v-card-text class="py-1 channel-body" @click="emit('open-detail', item)">
            <div class="text-caption text-truncate">{{ channelLine(item) }}</div>
            <div class="text-caption text-medium-emphasis">优先级 {{ item.priority }}</div>
          </v-card-text>
          <v-card-text class="py-1">
            <div class="d-flex flex-wrap ga-1">
              <span :class="['csx-badge', item.enabled ? 'csx-badge-green' : 'csx-badge-grey']">
                <span class="csx-badge-dot"></span>
                {{ item.enabled ? "已启用" : "已停用" }}
              </span>
              <span class="csx-badge csx-badge-grey">
                <v-icon icon="mdi-clock-outline" size="12" />
                {{ relativeTime(item.stats?.last_scan) }}
              </span>
              <span class="csx-badge csx-badge-pink">
                命中&nbsp;<span class="csx-tabular">{{ item.stats?.hits || 0 }}</span>
              </span>
              <span
                v-if="item.stats?.last_error"
                class="csx-badge csx-badge-red"
                :title="item.stats.last_error"
              >
                <span class="csx-badge-dot"></span>
                异常
              </span>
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
          </div>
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

/** Vuetify 色名 → .csx-badge 六色（typeColor 返回 primary/info/success 等）。 */
function badgeVariant(color) {
  const name = String(color || "").toLowerCase()
  if (name === "success") return "csx-badge-green"
  if (name === "warning") return "csx-badge-amber"
  if (name === "error") return "csx-badge-red"
  if (name === "pink" || name === "secondary") return "csx-badge-pink"
  if (name === "default" || name === "grey" || name === "disabled") return "csx-badge-grey"
  return "csx-badge-blue"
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
