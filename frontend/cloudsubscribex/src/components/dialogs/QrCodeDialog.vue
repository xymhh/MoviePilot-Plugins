<!-- 3.9.8：扫码登录弹层——复刻原型 L-3 扫码登录形态
  （.overlay/.sheet + .drive-qr-wrap/.drive-qr + .sheet-foot），不再用
  v-dialog/v-card。真码流程不变：GET /qrcode 取码（GET
  plugin/{id}/qrcode?provider&client_type）→ POST /qrcode/check
  轮询（3 秒起步、失败指数退避、上限 5 次）→ 成功 emit('success',
  {provider, credentials})，凭证由挂载方写回配置并刷新账号。
  加载中只显示“正在获取二维码…”进行中指示，不放占位假码；取码失败
  只显示失败文案与刷新按钮，不伪造二维码。 -->
<template>
  <Teleport to="body">
    <div
      v-if="modelValue"
      class="overlay csx-scope"
      :data-csx-theme="themeMode"
      @click.self="close">
      <div class="sheet" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <h3>{{ providerName }}扫码登录</h3>
          <button type="button" class="btn ghost icon sm" aria-label="关闭" @click="close">✕</button>
        </div>

        <div class="sheet-body">
          <div v-if="error" class="banner error flat">
            <span>{{ statusText }}</span>
          </div>

          <div v-if="loading" class="drive-qr-wrap">
            <div class="progress qr-loading-bar"><i class="indeterminate" /></div>
            <div class="drive-qr-tip">正在获取二维码...</div>
          </div>

          <div v-else-if="qrCode" class="drive-qr-wrap">
            <template v-if="channels.length">
              <div class="drive-qr-tip">扫码渠道</div>
              <div class="chips">
                <button
                  v-for="item in channels"
                  :key="item.value"
                  type="button"
                  :class="['chip', { on: channel === item.value }]"
                  @click="channel = item.value">
                  {{ item.title }}
                </button>
              </div>
            </template>
            <div class="drive-qr">
              <img :src="qrCode" :alt="`${providerName}登录二维码`" />
            </div>
            <div v-if="session?.user_code" class="qr-user-code">
              <span>授权码</span>
              <code class="mono">{{ session.user_code }}</code>
            </div>
            <div class="drive-qr-tip">{{ scanHint }}</div>
            <div class="drive-qr-sub">{{ statusText }}</div>
          </div>

          <div v-else class="drive-qr-wrap">
            <div class="drive-qr-tip">二维码获取失败</div>
            <div class="drive-qr-sub">请点击刷新按钮重试</div>
          </div>
        </div>

        <div class="sheet-foot">
          <button type="button" class="btn ghost sm" @click="close">关闭</button>
          <span class="spacer" />
          <button type="button" class="btn tonal sm" :disabled="loading" @click="loadQrCode">
            {{ loading ? "获取中…" : "刷新二维码" }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import {computed, onBeforeUnmount, onMounted, ref, watch} from "vue";
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js";
const { themeMode } = useCsxHostTheme();

const props = defineProps({
  modelValue: Boolean,
  api: { type: [Object, Function], required: true },
  provider: { type: String, default: "115" },
  pluginId: { type: String, default: "CloudSubscribeX" },
})
const emit = defineEmits(["update:modelValue", "success"])
const providerMeta = ref({});
const channels = computed(() => Array.isArray(providerMeta.value.channels) ? providerMeta.value.channels : []);
const providerName = computed(() => providerMeta.value.name || "网盘");
const scanHint = computed(() => providerMeta.value.hint || "请扫描二维码完成登录");
const channel = ref("alipaymini")
const loading = ref(false)
const qrCode = ref("")
const statusText = ref("")
const error = ref(false)
const session = ref(null)
let timer = null
let failures = 0
let pollInterval = 3000

function unwrapResponse(raw) {
  if (raw?.data && typeof raw.data === "object" && "success" in raw.data) {
    return raw.data
  }
  return raw || {}
}

function stopPolling() {
  if (timer) clearTimeout(timer)
  timer = null
}

function close() {
  stopPolling()
  session.value = null
  emit("update:modelValue", false)
}

function buildStatusPayload() {
  const {qrcode, qr_url, meta, interval, provider, ...values} = session.value || {};
  return {provider: props.provider, ...values};
}

function schedulePolling(delay = pollInterval) {
  if (!session.value || document.visibilityState === "hidden") return
  stopPolling()
  timer = setTimeout(
    async () => {
      timer = null
      await checkStatus()
      if (session.value) {
        const retryDelay = failures ? Math.min(pollInterval * 2 ** failures, 15000) : pollInterval
        schedulePolling(retryDelay)
      }
    },
    Math.max(0, delay),
  )
}

function handleVisibilityChange() {
  if (document.visibilityState === "hidden") {
    stopPolling()
  } else if (props.modelValue && session.value) {
    schedulePolling(0)
  }
}

async function checkStatus() {
  if (!session.value) return
  try {
    const result = unwrapResponse(
      await props.api.post(`plugin/${props.pluginId}/qrcode/check`, buildStatusPayload()),
    )
    if (result.success === false) {
      throw new Error(result.message || "检查登录状态失败")
    }
    failures = 0
    error.value = false
    statusText.value = result.message || "等待扫码"
    if (result.status === "success") {
      stopPolling()
      session.value = null
      emit("success", {
        provider: result.provider || props.provider,
        credentials: result.credentials || {},
      })
      statusText.value = "登录成功，凭证已写入配置"
      setTimeout(close, 800)
    } else if (["expired", "cancelled"].includes(result.status)) {
      stopPolling()
      session.value = null
      error.value = true
    }
  } catch (statusError) {
    failures += 1
    if (failures >= 5) {
      stopPolling()
      session.value = null
      error.value = true
      statusText.value = `${statusError.message || "检查登录状态失败"}，请刷新二维码重试`
    } else {
      statusText.value = `登录状态检查暂时失败，正在重试 (${failures}/5)`
    }
  }
}

async function loadQrCode() {
  stopPolling()
  session.value = null
  loading.value = true
  qrCode.value = ""
  providerMeta.value = {};
  error.value = false
  failures = 0
  statusText.value = "正在获取二维码..."
  try {
    const query = new URLSearchParams({
      provider: props.provider,
      client_type: channel.value,
    })
    const result = unwrapResponse(await props.api.get(`plugin/${props.pluginId}/qrcode?${query}`))
    if (result.success === false) {
      throw new Error(result.message || "获取二维码失败")
    }
    session.value = result.data?.data || result.data || result
    providerMeta.value = session.value.meta || {};
    qrCode.value = session.value.qrcode || ""
    if (!qrCode.value) throw new Error("接口未返回二维码")
    pollInterval = Math.max(2, Number(session.value.interval || 3)) * 1000
    const channelName =
      session.value.channel_name || channels.value.find((item) => item.value === channel.value)?.title || "客户端"
    statusText.value = channels.value.length ? `等待${channelName}扫码` : "等待扫码";
    schedulePolling()
  } catch (loadError) {
    error.value = true
    statusText.value = loadError.message || "获取二维码失败"
  } finally {
    loading.value = false
  }
}

watch([() => props.modelValue, () => props.provider], ([visible]) => (visible ? loadQrCode() : stopPolling()))
watch(channel, () => props.modelValue && channels.value.length && loadQrCode());
onMounted(() => document.addEventListener("visibilitychange", handleVisibilityChange))
onBeforeUnmount(() => {
  document.removeEventListener("visibilitychange", handleVisibilityChange)
  stopPolling()
})
</script>

<style scoped>
.qr-loading-bar {
  width: 188px;
}
.qr-loading-bar > i.indeterminate {
  width: 40% !important;
  animation: csx-qr-indeterminate 1.4s ease-in-out infinite alternate;
}
@keyframes csx-qr-indeterminate {
  from { margin-left: 0; }
  to { margin-left: 60%; }
}

.drive-qr img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.qr-user-code {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.82rem;
  color: var(--text2);
}
.qr-user-code code {
  background: var(--inset);
  border: 1px solid var(--hair2);
  border-radius: 7px;
  padding: 2px 8px;
  font-size: 0.82rem;
}
</style>
