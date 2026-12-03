// 3.8.1：七模块启用计数（与 PluginWorkbench 同一口径，供 DashboardPage
// 的功能格徽章与卡头“已启用 n / 8”用）。
// 口径：某模块算已启用当且仅当它的页签分组里至少有一个 type === "switch"
// 的字段当前配置值为真（Config.vue sectionSwitchCounts 同款）；签到服务
// 共用渠道管理页签的计数（签到属于渠道管理）。
// 数据源：plugin/form（当前配置模型）+ ui_options?scope=base/search
//（动态 schema 开关：搜索源 / 驱动 / 签到），分组结构复用
// config/tabFields.js 的 createTabSections，不复制口径。
// 就绪门控：配置模型与两路 options 都加载完且分组已展开前不显示数字，
// 避免早期 0/8 误导；调用方在 ready 前应显示中性“加载中”，绝不能
// 拿 null 渲染一个“—”占位（3.8.0 线上缺陷）。
import { computed, reactive, ref } from "vue";
import { createTabSections } from "../config/tabFields.js";

const TAB_VALUES = ["search", "subscribe", "download", "organize", "strm", "drive", "channels"];
const OPTION_SCOPES = ["base", "search"];

function unwrapResponse(raw) {
  if (raw?.data && typeof raw.data === "object" && "success" in raw.data) {
    return raw.data;
  }
  return raw || {};
}

export function useModuleSwitchCounts(api, pluginId) {
  const tabConfig = reactive({});
  const tabConfigLoaded = ref(false);
  const loadedScopes = ref(new Set());
  const tabOptions = reactive({
    sections: [],
    defaults: {},
    subscribes: [],
    mediaservers: [],
    mediaLibraryWebhookUrls: {},
    notificationTypes: [],
    cloudDrives: [],
    resourceTypes: [],
    sources: [],
    account: {},
    accounts: {},
    searchAccounts: {},
    pansou: {},
    dynamicOptionLoading: {},
    dynamicOptionErrors: {},
    driverSchemas: [],
    searchSchemas: [],
    checkinSchemas: { providers: [], groups: [] },
    rsshubInstances: [],
    rsshubLoading: false,
  });

  function fillSchemaDefaults(schemas) {
    (schemas || []).forEach((schema) => {
      (schema.groups || []).forEach((group) => {
        (group.fields || []).forEach((field) => {
          if (field.key && field.default !== undefined && field.default !== null) {
            if (!(field.key in tabConfig) || tabConfig[field.key] === "" || tabConfig[field.key] === null || tabConfig[field.key] === undefined) {
              tabConfig[field.key] = field.default;
            }
          }
        });
      });
    });
  }

  function applyOptions(data) {
    Object.entries(data.defaults || {}).forEach(([key, value]) => {
      if (!(key in tabConfig)) tabConfig[key] = value;
    });
    if (data.defaults && typeof data.defaults === "object") {
      tabOptions.defaults = data.defaults;
    }
    if (Array.isArray(data.driver_schemas)) {
      tabOptions.driverSchemas = data.driver_schemas;
      fillSchemaDefaults(tabOptions.driverSchemas);
    }
    if (Array.isArray(data.search_schemas)) {
      tabOptions.searchSchemas = data.search_schemas;
      fillSchemaDefaults(tabOptions.searchSchemas);
    }
    if (data.checkin_schemas && typeof data.checkin_schemas === "object") {
      tabOptions.checkinSchemas = data.checkin_schemas;
      fillSchemaDefaults(tabOptions.checkinSchemas.groups || []);
    }
    if (Array.isArray(data.sources)) tabOptions.sources = data.sources;
    if (Array.isArray(data.resource_types)) tabOptions.resourceTypes = data.resource_types;
    if (Array.isArray(data.cloud_drives)) tabOptions.cloudDrives = data.cloud_drives;
  }

  async function load() {
    const jobs = [];
    jobs.push(
      (async () => {
        try {
          const response = await api.get(`plugin/form/${pluginId}`);
          const data = response?.data?.model ? response.data : response;
          if (!data?.model || typeof data.model !== "object") return;
          Object.assign(tabConfig, JSON.parse(JSON.stringify(data.model)));
          tabConfigLoaded.value = true;
        } catch (_) {
          // 配置拉不到时 counts 保持未就绪，调用方显示加载中，不编造状态。
        }
      })(),
    );
    for (const scope of OPTION_SCOPES) {
      jobs.push(
        (async () => {
          try {
            const response = unwrapResponse(
              await api.get(`plugin/${pluginId}/ui_options?scope=${scope}`),
            );
            if (response.success === false) return;
            applyOptions(response.data?.data || response.data || response);
            loadedScopes.value = new Set([...loadedScopes.value, scope]);
          } catch (_) {
            // 某路 options 失败时该路开关不进统计，就绪门控会继续等；
            // 全部失败时调用方一直显示加载中，不回落到错误状态。
          }
        })(),
      );
    }
    await Promise.all(jobs);
  }

  const tabSections = computed(() => createTabSections(tabOptions, tabConfig));

  const counts = computed(() => {
    const result = {};
    for (const section of tabSections.value || []) {
      let count = 0;
      for (const group of section.groups || []) {
        for (const field of group.fields || []) {
          if (field?.type === "switch" && field?.key && tabConfig[field.key]) count += 1;
        }
      }
      result[section.value] = count;
    }
    return result;
  });

  const ready = computed(
    () =>
      tabConfigLoaded.value &&
      OPTION_SCOPES.every((scope) => loadedScopes.value.has(scope)) &&
      (tabSections.value || []).length > 0 &&
      (tabSections.value || []).every((section) => (section.groups || []).length > 0),
  );

  // 每模块是否已启用（签到共用渠道管理计数）；未就绪时为 null。
  const enabledByModule = computed(() => {
    if (!ready.value) return null;
    const result = {};
    for (const value of TAB_VALUES) {
      result[value] = Number(counts.value[value] || 0) > 0;
    }
    result.checkin = result.channels;
    return result;
  });

  const enabledCount = computed(() => {
    if (!ready.value) return null;
    return TAB_VALUES.reduce((total, value) => total + (Number(counts.value[value] || 0) > 0 ? 1 : 0), 0);
  });

  return { counts, ready, enabledByModule, enabledCount, load };
}
