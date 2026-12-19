<!-- 3.9.8 首页重构：网盘账户卡（复刻原型 §2.2 H-2，一节一节照搬）。
  原型结构：.card.span7 > .card-in > .card-head（cloud 图标 + h2“115 账户
  信息”+ 粉徽章“VIP”）> .card-body > .acct（44px 渐变头像环 + 名 +
  “VIP 有效期至 …”）+ .storage（“云端存储空间”行 + 8px 蓝粉渐变进度条
  + “使用率”行）。文案按原型：存储行是“已用 <b>X</b> / 总共 <b>Y</b>
  （剩余 Z）”、使用率行是“使用率 <b>96.0%</b>”（审计 H3/H4 指出的
  线上缺“总共”二字、卡头多刷新按钮两处已按原型改掉——卡头不再放刷新
  按钮，刷新走顶栏“刷新状态”，与 DashboardPage.refreshAll 同一路）。
  数值全部真实：数据源仍是已有的 ui_options?scope=drive（data.account，
  即体检用的同一份 user_my_info：{connected, user:{name,avatar,is_vip,
  is_forever_vip,vip_expire_date}, storage:{total,used,remaining}}），
  不新增后端接口，不写死原型演示数（101991011 / 2027-05-27 /
  110.73 TB 等只在原型里）。未登录时只显示后端给的错误文案，不编造数据。
  图标改原型 P 对象描边 SVG（cloud / user），不再用 v-icon / mdi。 -->
<template>
  <div class="card span7">
    <div class="card-in">
      <div class="card-head">
        <span class="ci" v-html="ico('cloud')" />
        <h2>{{ providerKey }} 账户信息</h2>
        <span v-if="connected && user.is_vip" class="badge pink">VIP</span>
        <span v-else-if="connected && user.is_vip === false" class="badge neutral">非VIP</span>
      </div>
      <div class="card-body">
        <div v-if="loading" class="acct">
          <div class="avatar"><div class="face" v-html="ico('user')" /></div>
          <div>
            <div class="aname">加载中…</div>
            <div class="asub">正在读取账户信息</div>
          </div>
        </div>
        <template v-else-if="!connected">
          <div class="acct">
            <div class="avatar"><div class="face" v-html="ico('user')" /></div>
            <div>
              <div class="aname">未登录</div>
              <div class="asub">{{ accountError || "未登录或登录已过期" }}</div>
            </div>
          </div>
          <div class="storage">
            <div class="sl"><span>去网盘驱动页扫码登录后点顶栏“刷新状态”。</span></div>
          </div>
        </template>
        <template v-else>
          <div class="acct">
            <div class="avatar">
              <div class="face">
                <img v-if="user.avatar" :src="user.avatar" :alt="user.name" />
                <span v-else v-html="ico('user')" />
              </div>
            </div>
            <div>
              <div class="aname">{{ user.name || "未知用户" }}</div>
              <div class="asub">{{ vipText }}</div>
            </div>
          </div>
          <div class="storage">
            <div class="sl">
              <span>云端存储空间</span>
              <span v-if="hasStorage">
                已用 <b>{{ storage.used }}</b> / 总共 <b>{{ storage.total }}</b>
                <template v-if="storage.remaining">（剩余 {{ storage.remaining }}）</template>
              </span>
              <span v-else>存储信息不可用</span>
            </div>
            <div v-if="hasStorage" class="bar"><i :style="{ width: `${storagePercent ?? 0}%` }" /></div>
            <div v-if="hasStorage" class="sl" style="margin-top: 7px">
              <span>使用率</span>
              <b>{{ storagePercent !== null ? storagePercent.toFixed(1) : "—" }}%</b>
            </div>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from "vue"

// 原型 P 对象描边 SVG，路径一字未改；本卡只用 cloud / user。
const ICONS = {
  cloud: '<path d="M7 18a4.5 4.5 0 1 1 .6-8.96A5.5 5.5 0 0 1 18.3 11 3.8 3.8 0 0 1 17.5 18H7z"/>',
  user: '<circle cx="12" cy="8" r="3.6"/><path d="M5 19.5c1.2-3.2 3.9-4.8 7-4.8s5.8 1.6 7 4.8"/>',
}
function ico(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`
}

const props = defineProps({
  // ui_options?scope=drive 的 data.account（缓存快照；刷新走 account/refresh）。
  account: { type: Object, default: () => ({}) },
  providerKey: { type: String, default: "115" },
  loading: { type: Boolean, default: false },
  // 保留：父组件仍可传刷新态（顶栏“刷新状态”期间）；本卡不再自带刷新按钮。
  refreshing: { type: Boolean, default: false },
})

const connected = computed(() => Boolean(props.account?.connected))
const user = computed(() => (props.account?.user && typeof props.account.user === "object" ? props.account.user : {}))
const storage = computed(() =>
  props.account?.storage && typeof props.account.storage === "object" ? props.account.storage : {},
)
const accountError = computed(() => String(props.account?.error || ""))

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

<style scoped>.avatar .face img{width:100%;height:100%;border-radius:50%;object-fit:cover;display:block;}</style>
