<!-- 3.8.1 首页重构：网盘账户卡（复刻原型）。
  双层卡（AppleBentoCard）+ 卡头“115 账户信息”+ 粉色 VIP 徽章；
  卡内：.csx-acct（44px 渐变头像环 + 名 + 副文案）+ .csx-storage
  面板（存储行 + 8px 蓝粉渐变进度条 + 使用率）。
  数据源是已有的 ui_options?scope=drive（data.account），即体检用的
  同一份 user_my_info 账户信息：{connected, user:{name,avatar,is_vip,
  is_forever_vip,vip_expire_date}, storage:{total,used,remaining}}，
  不新增后端接口，不写死原型演示数。未登录时只显示后端给的错误文案 +
  刷新按钮，不编造数据。 -->
<template>
  <AppleBentoCard :title="`${providerKey} 账户信息`" flush class="csx-span7">
    <template #badge>
      <span v-if="connected && user.is_vip" class="csx-badge csx-badge--pink">
        <span class="csx-badge-dot" />
        {{ vipLabel }}
      </span>
      <span v-else-if="connected && user.is_vip === false" class="csx-badge csx-badge--neutral">
        <span class="csx-badge-dot" />
        非VIP
      </span>
    </template>
    <template #actions>
      <v-btn
        icon="mdi-refresh"
        variant="text"
        size="small"
        :loading="refreshing"
        :disabled="loading"
        title="刷新账户信息"
        @click="emit('refresh')" />
    </template>
    <div v-if="loading" class="csx-acct">
      <v-skeleton-loader type="avatar" class="bg-transparent" />
      <div class="csx-acct-meta">
        <v-skeleton-loader type="text" class="bg-transparent" />
      </div>
    </div>
    <template v-else-if="!connected">
      <div class="csx-acct">
        <div class="csx-avatar">
          <div class="csx-face">
            <v-icon icon="mdi-account" size="22" />
          </div>
        </div>
        <div class="csx-acct-meta">
          <div class="csx-aname">未登录</div>
          <div class="csx-asub">{{ accountError || "未登录或登录已过期" }}</div>
        </div>
      </div>
      <div class="csx-storage">
        <div class="csx-sl">
          <span>去网盘驱动页扫码登录后点右上角刷新。</span>
        </div>
      </div>
    </template>
    <template v-else>
      <div class="csx-acct">
        <div class="csx-avatar">
          <div class="csx-face">
            <img v-if="user.avatar" :src="user.avatar" :alt="user.name" />
            <v-icon v-else icon="mdi-account" size="22" />
          </div>
        </div>
        <div class="csx-acct-meta">
          <div class="csx-aname">{{ user.name || "未知用户" }}</div>
          <div class="csx-asub">{{ vipText }}</div>
        </div>
      </div>
      <div class="csx-storage">
        <div class="csx-sl">
          <span>存储空间</span>
          <span v-if="hasStorage">已用 {{ storage.used }} / {{ storage.total }}</span>
          <span v-else>存储信息不可用</span>
        </div>
        <div v-if="hasStorage" class="csx-bar">
          <div class="csx-bar-fill" :style="{ width: `${storagePercent ?? 0}%` }" />
        </div>
        <div v-if="hasStorage" class="csx-storage-note">
          使用率 / {{ storagePercent !== null ? storagePercent.toFixed(1) : "—" }}%
          <span v-if="storage.remaining">（剩余 {{ storage.remaining }}）</span>
        </div>
      </div>
    </template>
  </AppleBentoCard>
</template>

<script setup>
import { computed } from "vue"
import AppleBentoCard from "../ui/AppleBentoCard.vue"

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

const vipText = computed(() => {
  if (!user.value.is_vip) return "普通账户"
  if (user.value.is_forever_vip) return "尊享永久 VIP 云端存储特权"
  return `VIP 有效期至 ${user.value.vip_expire_date || "未知"}`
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
/* 3.8.1：卡片与面板样式全在主题（.csx-bezel/.csx-acct/.csx-storage/
   .csx-bar）；本文件不写 scoped 视觉样式，避免两处口径漂移。 */
</style>
