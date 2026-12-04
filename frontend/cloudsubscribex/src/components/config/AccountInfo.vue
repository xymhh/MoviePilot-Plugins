<!-- 3.9.8：账号行按复刻原型 S7 账号行重做（.acct：44px 渐变头像环 .avatar +
  名称 .aname + 副文案 .asub + 徽章 .badge，行尾 subtle sm“刷新”按钮）：
  徽章按后端 connected 认“已登录/未登录”（3.9.6 起）；VIP 文案、积分、
  存储、详情行、未连接提示全部保留，只是换原型类。 -->
<template>
  <div class="account-info" :aria-busy="loading">
    <div v-if="loading && !hasLoadedInfo" class="account-skeleton">
      <v-skeleton-loader type="avatar" />
      <div class="account-skeleton-lines">
        <v-skeleton-loader type="text" />
        <v-skeleton-loader type="text" width="58%" />
      </div>
    </div>
    <div v-else class="acct">
      <span class="avatar">
        <span class="face">
          <img v-if="user.avatar" :src="user.avatar" :alt="user.name" class="account-avatar-img">
          <v-icon v-else icon="mdi-account-circle" size="22" />
        </span>
      </span>
      <div class="account-main">
        <div class="aname">
          {{ account.connected ? user.name || "未知用户" : "账号未连接" }}
          <span v-if="account.connected && user.badge" class="badge pink nodot">
            {{ user.badge }}
          </span>
          <span
            v-if="account.connected && user.membership_supported !== false"
            :class="['badge', 'nodot', user.is_vip ? 'amber' : 'neutral']">
            {{ vipText }}
          </span>
          <span :class="['badge', 'nodot', account.connected ? 'green' : 'red']">
            {{ account.connected ? "已登录" : "未登录" }}
          </span>
          <span
            v-if="account.connected && compact && hasPoints"
            class="badge blue nodot">
            {{ points.label || "可用积分" }} {{ formattedPoints }}
          </span>
        </div>
        <div v-if="account.connected && !compact && hasPoints" class="asub">
          <span>{{ points.label || "可用积分" }}</span>
          <b>{{ formattedPoints }}</b>
        </div>
        <div v-if="account.connected && hasStorageInfo" class="asub">
          已用 {{ storage.used || "未知" }} / {{ storage.total || "未知" }}
          <span v-if="storage.remaining">，剩余 {{ storage.remaining }}</span>
        </div>
        <div v-if="account.connected && details.length" class="account-details">
          <div v-for="item in details" :key="`${item.label}-${item.value}`" class="account-detail">
            <span class="account-detail-label">{{ item.label }}</span>
            <span class="account-detail-value">{{ formatDetailValue(item.value) }}</span>
          </div>
        </div>
        <div v-if="!account.connected" class="asub account-error">
          {{ account.error || "请填写登录凭证并保存配置" }}
        </div>
      </div>
      <button
        v-if="refreshable"
        type="button"
        class="btn subtle sm account-refresh"
        :disabled="loading || disabled"
        title="刷新账户信息"
        aria-label="刷新账户信息"
        @click="emit('refresh')">
        刷新
      </button>
    </div>
  </div>
</template>

<script setup>
import {computed} from "vue";

const props = defineProps({
  account: { type: Object, default: () => ({}) },
  compact: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  refreshable: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(["refresh"])
const user = computed(() => props.account.user || {})
const storage = computed(() => props.account.storage || {})
const points = computed(() => props.account.points || {})
const details = computed(() => {
  const list = Array.isArray(props.account.details) ? props.account.details : [];
  return list
    .filter((item) => item && typeof item === "object" && item.label && item.value !== undefined && item.value !== null && item.value !== "")
    .map((item) => ({
      ...item,
      value: formatDetailValue(item.value),
    }));
});
const hasLoadedInfo = computed(() => Boolean(props.account?.connected || props.account?.refreshed_at))
const hasPoints = computed(() => points.value.available !== undefined && points.value.available !== null)
const hasStorageInfo = computed(() => Boolean(storage.value.used || storage.value.total || storage.value.remaining))
const formattedPoints = computed(() => {
  const value = Number(points.value.available)
  return Number.isFinite(value) ? value.toLocaleString("zh-CN") : String(points.value.available || 0)
})
const vipText = computed(() => {
  if (user.value.vip_label) {
    return user.value.vip_expire_date
      ? `${user.value.vip_label} 至 ${user.value.vip_expire_date}`
      : user.value.vip_label
  }
  if (!user.value.is_vip) return "非VIP"
  if (user.value.is_forever_vip) return "永久VIP"
  return user.value.vip_expire_date ? `VIP 至 ${user.value.vip_expire_date}` : "VIP"
})

function formatDetailValue(val) {
  if (val === null || val === undefined) return "";
  const text = String(val).trim();
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}/.test(text)) {
    const d = new Date(text);
    if (!isNaN(d.getTime())) {
      const pad = (n) => String(n).padStart(2, "0");
      const y = d.getFullYear();
      const m = pad(d.getMonth() + 1);
      const day = pad(d.getDate());
      const h = pad(d.getHours());
      const min = pad(d.getMinutes());
      const s = pad(d.getSeconds());
      return `${y}-${m}-${day} ${h}:${min}:${s}`;
    }
  }
  return text;
}
</script>

<style scoped>
/* 原型 .acct/.avatar/.aname/.asub/.badge 由 csx-prototype.css 给；
   这里只留本组件的布局（主列占满、刷新按钮贴右）与详情行、头像图、错误文案。 */
.account-info {
  min-height: 76px;
  padding: 4px 0;
}

.account-main {
  flex: 1;
  min-width: 0;
}

.account-main .aname {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.account-main .asub b {
  color: var(--text);
  font-weight: 620;
}

.account-avatar-img {
  width: 100%;
  height: 100%;
  border-radius: 50%;
  object-fit: cover;
}

.account-refresh {
  flex: none;
  margin-left: auto;
}

.account-details {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 4px;
}

.account-detail {
  display: flex;
  gap: 8px;
  font-size: 0.76rem;
  color: var(--text2);
  line-height: 1.5;
}

.account-detail-label {
  flex: none;
}

.account-detail-value {
  min-width: 0;
  overflow-wrap: anywhere;
  color: var(--text);
}

.account-error {
  color: var(--amber);
}

.account-skeleton {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 12px;
}

.account-skeleton :deep(.v-skeleton-loader) {
  background: transparent;
}

.account-skeleton-lines {
  flex: 1 1 auto;
  min-width: 0;
}
</style>
