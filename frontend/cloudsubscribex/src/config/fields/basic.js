export function createBasicSection(cloudDriveItems, options = {}) {
  return {
    value: "basic",
    title: "基础设置",
    icon: "mdi-cog-outline",
    groups: [
      {
        title: "全局运行",
        hint: "插件总开关与全局行为",
        icon: "mdi-play-circle-outline",
        fields: [
          {key: "enabled", label: "启用插件", type: "switch", cols: 4},
          {
            key: "show_sidebar_nav",
            label: "启用左侧导航",
            type: "switch",
            hint: "刷新主界面生效",
            cols: 4,
          },
          {
            key: "agent_enabled",
            label: "启用智能体工具",
            type: "switch",
            hint: "允许智能体查询与调度",
            cols: 4,
          },
          {
            key: "direct_transfer_enabled",
            label: "链接直达转存",
            type: "switch",
            hint: "消息中的网盘链接直接转存",
            cols: 4,
          },
          {
            key: "title_subscribe_enabled",
            label: "片名自动订阅",
            type: "switch",
            hint: "对话框发片名先由平台出候选，选定后建订阅并搜索",
            detail: "发片名后只要还有未消费的登记，点选即接入。",
            cols: 4,
          },
          {
            key: "subscribe_all_missing_seasons",
            label: "手动订阅补齐缺集季",
            type: "switch",
            hint: "发片名或手动建订阅时，按媒体库缺集为每一季各建一条订阅，而不是只订第 1 季",
            cols: 4,
          },
          {
            key: "subscribe_skip_season_zero",
            label: "跳过第 0 季",
            type: "switch",
            hint: "不订阅特辑 (S00)",
            cols: 4,
          },
          {
            key: "subscribe_season_limit",
            label: "最多补建季数",
            type: "number",
            hint: "0 表示不限",
            min: 0,
            cols: 4,
          },
          {
            key: "platform_transfer_history_enabled",
            label: "写入整理历史",
            type: "switch",
            cols: 4,
          },
          {
            key: "takeover_new_subscribes",
            label: "拦截新增订阅",
            type: "switch",
            hint: "新增订阅由插件统一调度",
            cols: 4,
          },
          {
            key: "cron",
            label: "订阅执行周期",
            type: "cron",
            hint: "自动搜索调度执行周期",
            placeholder: "30 2,10,18 * * *",
            cols: 8,
          },
          {
            key: "mp_base_url",
            label: "MoviePilot 内部地址",
            type: "text",
            hint: "MP 自己拉合成种子用的地址，与 MP 同进程时默认 localhost 即可",
            placeholder: "http://127.0.0.1:3000",
            cols: 8,
          },
        ],
      },
      {
        title: "订阅接管时段",
        icon: "mdi-clock-outline",
        fields: [
          {
            key: "block_system_subscribe",
            label: "始终接管系统订阅",
            hint: "全天由插件接管调度",
            type: "switch",
            cols: 4,
          },
          {
            key: "platform_download_policy",
            label: "平台下载策略",
            type: "select",
            items: [
              {title: "允许下载并整理", value: "allow"},
              {title: "阻止搜索及下载", value: "block"},
              {title: "转为网盘离线下载", value: "cloud"},
            ],
            hint: "接管期内 PT/RSS 下载行为",
            cols: 8,
          },
          {
            // 3.9.6 P0-4：原型平台下载策略四档。与上面三档不是同一语义：
            // 三档管“接管期内 PT/RSS 下载行为”，本字段管“订阅资源走 115
            // 还是本地下载”。本轮只做存储 + 下发 + 展示：后端尚无消费方，
            // 下载路由仍按 Howard 2026-12-03 11:14 定死的架构（非 115 源
            // 下载到本地 /downloads/ 走 MP 整理链，115 分享直存转存目录），
            // 执行接线待后续；不要把本字段与 platform_download_policy 混用。
            // 注意：订阅管理页签的“接管设置”组按 key 挑字段（tabFields.js），
            // 需在该表补本键才会在订阅管理页显示，定义本身已在此落地。
            key: "platform_download_strategy",
            label: "下载来源策略",
            type: "select",
            items: [
              {title: "优先 115", value: "prefer_115"},
              {title: "优先本地下载", value: "prefer_local"},
              {title: "仅 115", value: "only_115"},
              {title: "仅本地下载", value: "only_local"},
            ],
            hint: "订阅资源走 115 还是本地下载的优先级",
            cols: 8,
          },
          {
            key: "block_start_time",
            label: "接管开始",
            type: "time",
            cols: 4,
            show: (config) => !config.block_system_subscribe,
          },
          {
            key: "block_end_time",
            label: "接管结束",
            type: "time",
            cols: 4,
            show: (config) => !config.block_system_subscribe,
          },
        ],
      },
      {
        title: "提供方设置",
        icon: "mdi-cloud-outline",
        fields: [
          {
            key: "cloud_drive",
            label: "当前转存网盘",
            type: "select",
            items: cloudDriveItems,
            cols: 4,
          },
          {
            key: "media_servers",
            label: "启用媒体库",
            type: "select",
            items: options.mediaservers || [],
            multiple: true,
            hint: "用于入库检查与洗版基线读取",
            cols: 8,
          },
          {
            key: "period_episode_rules",
            label: "期集换算规则",
            type: "textarea",
            placeholder: "现在就出发 = 2",
            hint: "每行一条「节目名 = 每期集数」，用于期号综艺",
            detail: "填 2 时第 3 期上 → E05、第 3 期下 → E06。留空表示期号就是集号；文件名里已有 SxxExx 的以明确标记为准。",
            cols: 12,
          },
          {
            key: "media_server_ignore_paths",
            label: "忽略媒体库路径",
            type: "textarea",
            placeholder: "/media/strm/115网盘分享",
            hint: "每行一个路径前缀；分享 STRM 库路径不计入已入库与缺集",
            cols: 12,
          },
        ],
      },
    ],
  }
}
