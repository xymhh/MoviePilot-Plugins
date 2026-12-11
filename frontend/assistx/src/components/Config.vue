<script setup>
import { onMounted, reactive, ref } from "vue";
import { apiGet, apiPost } from "../utils/api";

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "ZhuShouX" },
  initialConfig: { type: Object, default: null },
  embedded: { type: Boolean, default: false },
});
const emit = defineEmits(["saved"]);

const SECRET_KEYS = ["pansou_password", "gopeed_token", "mp_search_secret"];
const form = reactive({
  pansou_url: "",
  pansou_auth_enabled: false,
  pansou_username: "",
  pansou_password: "",
  pansou_timeout: 60,
  pansou_proxy: "",
  pansou_plugins: [],
  pansou_channels: [],
  pansou_cloud_types: [],
  gopeed_url: "",
  gopeed_token: "",
  gopeed_download_dir: "",
  gopeed_max_concurrent: 2,
  mp_search_enabled: true,
  mp_search_snapshot_ttl_hours: 24,
  mp_search_result_limit: 20,
  mp_base_url: "",
  pack_enabled: true,
  pack_use_missing: true,
  pack_max_shares: 8,
  organize_after_download: true,
  organize_poll_interval_seconds: 30,
});
Object.keys(form).forEach((key) => {
  if (props.initialConfig && key in props.initialConfig) form[key] = props.initialConfig[key];
});

const saving = ref(false);
const testing = ref("");
const message = ref("");
const messageColor = ref("info");
const panOptions = reactive({ plugins: [], channels: [], cloudTypes: [] });
const secretFlags = reactive({ has_mp_search_secret: false });

function notify(text, color = "info") {
  message.value = text;
  messageColor.value = color;
}

async function loadPansouOptions() {
  try {
    const res = await apiGet(props.api, props.pluginId, "pansou/options");
    if (res.success && res.data) {
      panOptions.plugins = res.data.plugins || [];
      panOptions.channels = res.data.channels || [];
      panOptions.cloudTypes = res.data.cloud_types || [];
    }
  } catch (error) {
    notify(String(error), "warning");
  }
}

onMounted(async () => {
  // 服务端配置是脱敏视图（密码/令牌为空 + has_xxx 标记），仅回填非敏感字段；
  // 脱敏空串不是用户输入，保留表单空串表示“未修改”。
  try {
    const res = await apiGet(props.api, props.pluginId, "config");
    if (res.success && res.data) {
      Object.keys(form).forEach((key) => {
        if (SECRET_KEYS.includes(key)) return;
        if (key in res.data) form[key] = res.data[key];
      });
      secretFlags.has_mp_search_secret = Boolean(res.data.has_mp_search_secret);
    }
  } catch (error) {
    notify(String(error), "error");
  }
  await loadPansouOptions();
});

async function save() {
  saving.value = true;
  try {
    const payload = {};
    Object.keys(form).forEach((key) => {
      // 脱敏空串/未修改的密钥不回传，避免覆盖已保存的真实值
      if (SECRET_KEYS.includes(key) && !form[key]) return;
      payload[key] = form[key];
    });
    const res = await apiPost(props.api, props.pluginId, "config", payload);
    if (!res.success) throw new Error(res.message || "保存失败");
    notify("配置已保存", "success");
    emit("saved", res.data || { ...form });
  } catch (error) {
    notify(String(error), "error");
  } finally {
    saving.value = false;
  }
}

async function testStatus() {
  testing.value = "status";
  try {
    const res = await apiGet(props.api, props.pluginId, "status");
    if (!res.success) throw new Error(res.message || "状态检查失败");
    const data = res.data || {};
    const pansou = data.pansou?.ok
      ? "已连接"
      : `未连接${data.pansou?.error ? "：" + data.pansou.error : ""}`;
    const gopeed = data.gopeed?.ok
      ? "已连接"
      : `未连接${data.gopeed?.error ? "：" + data.gopeed.error : ""}`;
    notify(
      `盘搜：${pansou}；Gopeed：${gopeed}`,
      data.pansou?.ok && data.gopeed?.ok ? "success" : "warning",
    );
    emit("saved", { ...form });
  } catch (error) {
    notify(String(error), "error");
  } finally {
    testing.value = "";
  }
}
</script>

<template>
  <div class="assistx-config">
    <v-alert
      v-if="message"
      :type="messageColor"
      variant="tonal"
      density="compact"
      class="mb-3"
    >
      {{ message }}
    </v-alert>

    <v-card class="mb-3" variant="outlined">
      <v-card-title class="text-subtitle-1 font-weight-bold">
        <v-icon icon="mdi-magnify-web" class="mr-2" />盘搜（PanSou）
      </v-card-title>
      <v-card-text>
        <v-row>
          <v-col cols="12" md="8">
            <v-text-field
              v-model="form.pansou_url"
              label="服务地址"
              placeholder="https://so.252035.xyz/"
              hide-details
            />
          </v-col>
          <v-col cols="12" md="4">
            <v-text-field
              v-model.number="form.pansou_timeout"
              label="请求超时（秒）"
              type="number"
              :min="5"
              :max="120"
              hide-details
            />
          </v-col>
          <v-col cols="12" md="4">
            <v-switch
              v-model="form.pansou_auth_enabled"
              label="启用身份认证"
              hide-details
              density="compact"
            />
          </v-col>
          <template v-if="form.pansou_auth_enabled">
            <v-col cols="12" md="4">
              <v-text-field
                v-model="form.pansou_username"
                label="用户名"
                hide-details
                autocomplete="username"
              />
            </v-col>
            <v-col cols="12" md="4">
              <v-text-field
                v-model="form.pansou_password"
                label="密码"
                type="password"
                hide-details
                autocomplete="current-password"
              />
            </v-col>
          </template>
          <v-col cols="12">
            <v-select
              v-model="form.pansou_plugins"
              label="插件 / 聚合源（多选，留空 = 全部）"
              :items="panOptions.plugins"
              item-title="title"
              item-value="value"
              multiple
              chips
              closable-chips
              clearable
              hide-details
            />
          </v-col>
          <v-col cols="12">
            <v-select
              v-model="form.pansou_channels"
              label="频道（多选，留空 = 全部）"
              :items="panOptions.channels"
              item-title="title"
              item-value="value"
              multiple
              chips
              closable-chips
              clearable
              hide-details
            />
          </v-col>
          <v-col cols="12">
            <v-select
              v-model="form.pansou_cloud_types"
              label="网盘类型（多选，留空 = 全部）"
              :items="panOptions.cloudTypes"
              item-title="title"
              item-value="value"
              multiple
              chips
              closable-chips
              clearable
              hide-details
            />
          </v-col>
          <v-col cols="12">
            <v-text-field
              v-model="form.pansou_proxy"
              label="代理（可选）"
              placeholder="http://127.0.0.1:7890"
              hide-details
              clearable
            />
          </v-col>
        </v-row>
      </v-card-text>
    </v-card>

    <v-card class="mb-3" variant="outlined">
      <v-card-title class="text-subtitle-1 font-weight-bold">
        <v-icon icon="mdi-download" class="mr-2" />Gopeed 下载器
      </v-card-title>
      <v-card-text>
        <v-row>
          <v-col cols="12" md="6">
            <v-text-field
              v-model="form.gopeed_url"
              label="服务地址"
              placeholder="http://127.0.0.1:9999"
              hide-details
            />
          </v-col>
          <v-col cols="12" md="6">
            <v-text-field
              v-model="form.gopeed_token"
              label="接口令牌（可选）"
              type="password"
              hide-details
              autocomplete="off"
            />
          </v-col>
          <v-col cols="12" md="6">
            <v-text-field
              v-model="form.gopeed_download_dir"
              label="下载目录"
              placeholder="/app/Downloads"
              hint="留空=自动使用 Gopeed 服务端下载目录"
              persistent-hint
            />
          </v-col>
          <v-col cols="12" md="6">
            <v-text-field
              v-model.number="form.gopeed_max_concurrent"
              label="最大并发任务数"
              type="number"
              :min="1"
              :max="20"
              hide-details
            />
          </v-col>
        </v-row>
      </v-card-text>
    </v-card>

    <v-card class="mb-3" variant="outlined">
      <v-card-title class="text-subtitle-1 font-weight-bold">
        <v-icon icon="mdi-folder-move" class="mr-2" />下载与整理（下载完成后直接提交 MP）
      </v-card-title>
      <v-card-text>
        <v-row>
          <v-col cols="12" md="8">
            <v-switch
              v-model="form.organize_after_download"
              label="下载完成后启用 MP 整理"
              hide-details
              density="compact"
            />
            <div class="text-caption text-medium-emphasis">
              仅处理本插件下载完成的文件，直接提交 MoviePilot 整理；整理目录匹配、分类和重命名跟随 MP 的目录匹配规则及命名模板，请在 MP 中配置。关闭后仅下载。
            </div>
          </v-col>
          <v-col cols="12" md="4">
            <v-text-field
              v-model.number="form.organize_poll_interval_seconds"
              label="轮询间隔（秒）"
              type="number"
              :min="5"
              :max="3600"
              hide-details
            />
          </v-col>
        </v-row>
        <v-divider class="my-3" />
        <div class="text-caption font-weight-bold mb-2">拆包选集</div>
        <v-row>
          <v-col cols="12" md="4">
            <v-switch
              v-model="form.pack_enabled"
              label="启用多分享拆包下载"
              hide-details
              density="compact"
            />
          </v-col>
          <v-col cols="12" md="4">
            <v-switch
              v-model="form.pack_use_missing"
              label="只下载 MP 缺集（关=整包下）"
              hide-details
              density="compact"
            />
          </v-col>
          <v-col cols="12" md="4">
            <v-text-field
              v-model.number="form.pack_max_shares"
              label="一次最多合并分享数"
              type="number"
              :min="1"
              :max="64"
              hide-details
            />
          </v-col>
        </v-row>
      </v-card-text>
    </v-card>

    <v-card class="mb-3" variant="outlined">
      <v-card-title class="text-subtitle-1 font-weight-bold">
        <v-icon icon="mdi-magnify" class="mr-2" />MP 搜索接管
      </v-card-title>
      <v-card-text>
        <v-row>
          <v-col cols="12" md="6">
            <v-switch
              v-model="form.mp_search_enabled"
              label="接管 MoviePilot 原生搜索页（结果来自盘搜）"
              hide-details
              density="compact"
            />
          </v-col>
          <v-col cols="12" md="3">
            <v-text-field
              v-model.number="form.mp_search_snapshot_ttl_hours"
              label="快照有效期（小时）"
              type="number"
              :min="1"
              :max="720"
              hide-details
            />
          </v-col>
          <v-col cols="12" md="6">
            <v-text-field
              v-model.number="form.mp_search_result_limit"
              label="每次搜索最多返回条数"
              type="number"
              :min="1"
              :max="20"
              hide-details
            />
          </v-col>
          <v-col cols="12">
            <v-text-field
              v-model="form.mp_base_url"
              label="服务地址（MP 下载器拉取种子用）"
              placeholder="http://127.0.0.1:3000"
              hint="留空则使用宿主配置或默认地址；外网访问请填 MP 的外网地址"
              persistent-hint
              hide-details="auto"
            />
          </v-col>
          <v-col cols="12">
            <div class="text-caption text-medium-emphasis">
              分享快照与签名密钥由插件自动生成并保存在配置中；{{
                secretFlags.has_mp_search_secret
                  ? "密钥已生成"
                  : "保存配置后自动生成密钥"
              }}。 搜索结果点击下载时，插件会把盘搜链接转成合成种子交给 MP
              下载器。
            </div>
          </v-col>
          <v-col cols="12">
            <div class="text-caption text-medium-emphasis">
              拆包选集（多分享取交集、按缺集下载）设置见「下载与整理」卡片。
            </div>
          </v-col>
        </v-row>
      </v-card-text>
    </v-card>

    <div class="d-flex">
      <v-btn color="primary" :loading="saving" @click="save">
        <v-icon icon="mdi-content-save" start />保存配置
      </v-btn>
      <v-btn
        class="ml-2"
        variant="tonal"
        :loading="testing === 'status'"
        @click="testStatus"
      >
        <v-icon icon="mdi-connection" start />检查连接
      </v-btn>
    </div>
  </div>
</template>
