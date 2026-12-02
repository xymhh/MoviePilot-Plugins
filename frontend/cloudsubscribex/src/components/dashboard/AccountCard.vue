<!-- 3.7.0 首页重构：网盘账户卡（115STRM 首页账户卡的 plain Vuetify 翻译）。
  数据源是已有的 ui_options?scope=drive（data.account），即体检 _check_drive
  用的同一份 user_my_info 账户信息（drive/p115/client.py get_account_info）：
  {connected, user:{name,avatar,is_vip,is_forever_vip,vip_expire_date},
   storage:{total,used,remaining}}，不新增后端接口。存储占用是 size_format
  字符串（如 "1.23TB"），百分比在前端解析换算。未登录时只显示后端给的
  错误文案 + 刷新按钮，不编造数据。
  3.7.4：按 115STRM 视觉对照精简（D04/D07/D08/D14/D18/D25）——卡头去
  tonal 气泡改 18px 裸图标（头像本身保留）、标题 14px/600、卡头下
  hairline + 淡 tint 底、卡片圆角统一 12px、存储进度条改 8px 蓝粉渐变。 -->
<template>
  <v-card variant="outlined" class="account-card csx-card">
    <v-card-item class="csx-card-head">
      <template #prepend>
        <v-avatar size="40">
          <v-img v-if="user.avatar" :src="user.avatar" :alt="user.name" />
          <v-icon v-else icon="mdi-account-circle" size="18" color="primary" />
        </v-avatar>
      </template>
      <v-card-title class="csx-card-title text-truncate">
        {{ connected ? user.name || "未知用户" : "未登录" }}
      </v-card-title>
      <v-card-subtitle>{{ providerKey }} 网盘账户</v-card-subtitle>
      <template #append>
        <v-chip
          v-if="connected && user.is_vip !== null && user.is_vip !== undefined"
          size="small"
          variant="tonal"
          :color="user.is_vip ? 'pink' : 'default'"
          :prepend-icon="user.is_vip ? 'mdi-crown' : undefined">
          {{ vipLabel }}
        </v-chip>
        <v-btn
          icon="mdi-refresh"
          variant="text"
          size="small"
          :loading="refreshing"
          :disabled="loading"
          title="刷新账户信息"
          @click="emit('refresh')" />
      </template>
    </v-card-item>
    <v-card-text>
      <v-skeleton-loader v-if="loading" type="list-item-two-line" class="bg-transparent" />
      <v-alert v-else-if="!connected" type="warning" variant="tonal" density="compact" class="mb-0">
        {{ accountError || "未登录或登录已过期，去网盘驱动页扫码登录后点右上角刷新。" }}
      </v-alert>
      <template v-else>
        <div class="d-flex align-baseline justify-space-between flex-wrap ga-2 mb-2">
          <span class="text-caption font-weight-bold">
            存储空间
            <span v-if="storagePercent !== null" class="text-medium-emphasis">({{ storagePercent.toFixed(1) }}%)</span>
          </span>
          <span v-if="hasStorage" class="text-caption">
            已用
            <strong>{{ storage.used }}</strong>
            / {{ storage.total }}
            <span class="text-medium-emphasis">(剩余 {{ storage.remaining }})</span>
          </span>
          <span v-else class="text-caption text-medium-emphasis">存储信息不可用</span>
        </div>
        <v-progress-linear
          v-if="hasStorage"
          :model-value="storagePercent ?? 0"
          class="account-progress"
          height="8"
          rounded />
        <div class="text-caption text-medium-emphasis mt-2">
          {{
            user.is_vip
              ? user.is_forever_vip
                ? "尊享永久 VIP 云端存储特权"
                : `VIP 有效期至 ${user.vip_expire_date || "未知"}`
              : "普通账户"
          }}
        </div>
      </template>
    </v-card-text>
  </v-card>
</template>

<script setup>
import { computed } from "vue"

const props = defineProps({
  // ui_options?scope=drive 的 data.account（缓存快照；刷新走 account/refresh）。
  account: { type: Object, default: () => ({}) },
  providerKey: { type: String, default: "115" },
  loading: { type: Boolean, default: false },
  refreshing: { type: Boolean, default: false },
})
const emit = defineEmits(["refresh"])

const connected = computed(() => Boolean(props.account?.connected))
const user = computed(() => (props.account?.user && typeof props.account.user === "object" ? props.account.user : {}))
const storage = computed(() =>
  props.account?.storage && typeof props.account.storage === "object" ? props.account.storage : {},
)
const accountError = computed(() => String(props.account?.error || ""))

const vipLabel = computed(() => {
  if (!user.value.is_vip) return "非VIP"
  if (user.value.is_forever_vip) return "永久VIP"
  return `VIP 至 ${user.value.vip_expire_date || "未知"}`
})

// size_format 字符串（如 "1.23TB" / "800GB"）换算成字节，只用于算占用百分比。
function parseSize(text) {
  const match = String(text || "")
    .trim()
    .match(/^([\d.]+)\s*([KMGTPE]?B)$/i)
  if (!match) return null
  const units = { B: 0, KB: 1, MB: 2, GB: 3, TB: 4, PB: 5, EB: 6 }
  const power = units[match[2].toUpperCase()]
  if (power === undefined) return null
  const value = Number(match[1])
  return Number.isFinite(value) ? value * 1024 ** power : null
}

const hasStorage = computed(() => Boolean(storage.value.used && storage.value.total))
const storagePercent = computed(() => {
  const used = parseSize(storage.value.used)
  const total = parseSize(storage.value.total)
  if (used === null || total === null || total <= 0) return null
  return Math.max(0, Math.min(100, (used / total) * 100))
})
</script>

<style scoped>
/* 3.7.4：首页统一卡片——outlined 一种样式、圆角 12px（与设置组卡片
   一致）、零阴影；卡头 hairline + 淡 tint 底；标题 14px/600（与设置组
   .group-title 同档）。 */
.csx-card {
  border-radius: 12px;
}

.csx-card-head {
  border-bottom: 1px solid rgba(var(--v-border-color), 0.12);
  background: linear-gradient(90deg, rgba(var(--v-theme-primary), 0.06), rgba(var(--v-theme-primary), 0.02));
}

.csx-card-title {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
}

/* 3.7.4：存储进度条与任务进度条统一——8px 蓝粉渐变，不再 ≥90% 变 warning。 */
.account-progress :deep(.v-progress-linear__determinate) {
  background: linear-gradient(90deg, rgb(var(--v-theme-primary)), #f5abb9) !important;
}
</style>
