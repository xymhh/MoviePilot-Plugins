// 3.8.0：网盘驱动静态字段（手填）。
//
// 来源：~/workspace/goals/moviepilot-plugin-development/hidden_files/drive.json
//（已核实的 30 项：115账号 4 + 请求超时 9 + 网盘驱动 17），
// 与 drive/p115/definition.py 的“网盘驱动”动态 schema 同一批键，
// 值逐字照搬 drive.json。
// 用途：后端未下发 driver_schemas 时的静态兜底（离线/测试）；
// 后端下发了动态 schema 时 createDriveSection 优先用动态 schema，
// 静态兜底不渲染，避免同一 key 出现两次。
// 注意：drive.json 的分片并发默认是 2（0 只表示“单流顺序”的语义，
// 见 hint），上传代理默认空、placeholder 为 http://mihomo:7890。
export const DRIVE_STATIC_GROUPS = [
  {
    title: "115账号",
    tab: "115",
    fields: [
      { key: "account_info", type: "account" },
      {
        key: "cookies",
        label: "115 Cookie",
        type: "password",
        default: "",
        hint: "可直接填写或点击右侧二维码按钮扫码登录",
      },
      {
        key: "p115_transfer_path",
        label: "网盘转存路径",
        type: "cloud-directory",
        placeholder: "/",
        default: "/",
        hint: "115 分享和离线任务先保存到此路径，跨盘临时目录也创建在此路径下。",
      },
      {
        key: "p115_media_path",
        label: "媒体库目录",
        type: "cloud-directory",
        placeholder: "/",
        default: "/",
        hint: "最终媒体从此目录开始按平台规则分类；默认 / 表示网盘根目录。",
      },
    ],
  },
  {
    title: "请求超时",
    tab: "115",
    hint: "仅作用于 115 网盘 API；0 表示该项不限制。",
    fields: [
      { key: "timeout_enabled", label: "启用请求超时控制", type: "switch", default: true },
      { key: "timeout_default_connect", label: "普通连接超时（秒）", type: "number", default: 30 },
      { key: "timeout_default_pool", label: "普通连接池超时（秒）", type: "number", default: 15 },
      { key: "timeout_default_read", label: "普通读取超时（秒）", type: "number", default: 60 },
      { key: "timeout_default_write", label: "普通写入超时（秒）", type: "number", default: 60 },
      { key: "timeout_slow_connect", label: "慢操作连接超时（秒）", type: "number", default: 30 },
      { key: "timeout_slow_pool", label: "慢操作连接池超时（秒）", type: "number", default: 15 },
      { key: "timeout_slow_read", label: "慢操作读取超时（秒）", type: "number", default: 300 },
      { key: "timeout_slow_write", label: "慢操作写入超时（秒）", type: "number", default: 300 },
    ],
  },
  {
    title: "网盘驱动",
    tab: "115",
    hint: "上传引擎、校验、续传、并发/分片、熔断、代理、每日上限、429 退避与限速。",
    detail:
      "115 Cookie 在上方「115账号」组配置（扫码或直接填写），驱动与旧栈共用同一份 Cookie，这里不再重复放 Cookie 字段。改后重建驱动生效（熔断热更新除外）。",
    fields: [
      {
        key: "upload_engine",
        label: "上传引擎",
        type: "select",
        default: "auto",
        hint: "auto：p115oss 失败自动回落 oss2，单引擎失败即报。",
        options: [
          { title: "自动（p115oss 首选，失败回落 oss2）", value: "auto" },
          { title: "p115oss（只走 p115oss，失败不回落）", value: "p115oss" },
          { title: "oss2（只走 oss2，失败不回落）", value: "oss2" },
        ],
      },
      {
        key: "upload_verify_enabled",
        label: "上传后校验",
        type: "switch",
        default: true,
        hint: "上传后按大小核对目标文件，有 SHA1 时再按 SHA1。",
      },
      {
        key: "upload_verify_retries",
        label: "校验失败重传次数",
        type: "number",
        default: 2,
        hint: "校验失败后整文件重传的总次数（含首次），1–5。",
      },
      {
        key: "upload_resume_enabled",
        label: "断点续传",
        type: "switch",
        default: true,
        hint: "仅 oss2 路径生效，失败只重传失败分片。",
      },
      {
        key: "cross_transfer_upload_concurrency",
        label: "上传分片并发数",
        type: "number",
        default: 2,
        hint: "0=单流顺序（最稳），>0 并发分片，上限 16。",
      },
      {
        key: "cross_transfer_upload_partsize_mb",
        label: "上传分片大小（MB）",
        type: "number",
        default: 64,
        hint: "5–512，越大建连次数越少，失败重传代价越大。",
      },
      {
        key: "cross_transfer_upload_breaker_threshold",
        label: "上传熔断阈值",
        type: "number",
        default: 5,
        hint: "连续失败几次后打开熔断器。",
      },
      {
        key: "cross_transfer_upload_breaker_cooldown_seconds",
        label: "上传熔断冷却（秒）",
        type: "number",
        default: 300,
        hint: "熔断打开后多久内新上传直接跳过。",
      },
      {
        key: "cross_transfer_upload_proxy",
        label: "上传代理地址",
        type: "text",
        default: "",
        placeholder: "http://mihomo:7890",
        hint: "OSS 分片上传走此代理，115 API 直连；留空则直连。",
      },
      {
        key: "cross_transfer_upload_proxy_username",
        label: "上传代理用户名",
        type: "text",
        default: "",
        hint: "无鉴权可留空。",
      },
      {
        key: "cross_transfer_upload_proxy_password",
        label: "上传代理密码",
        type: "password",
        default: "",
        hint: "无鉴权可留空。",
      },
      {
        key: "cross_transfer_daily_upload_limit_gb",
        label: "每日真实上传上限（GB）",
        type: "number",
        default: 900,
        hint: "防 115 限流/封控；秒传命中 0 字节不计数。",
      },
      {
        key: "upload_429_backoff_base_delay",
        label: "429 退避初值（秒）",
        type: "number",
        default: 5.0,
        hint: "被 115 限流（429）后首次等待秒数，指数翻倍、±20% 抖动。",
      },
      {
        key: "upload_429_backoff_factor",
        label: "429 退避倍数",
        type: "number",
        default: 2.0,
        hint: "429 退避指数底数，1.0–10。",
      },
      {
        key: "upload_429_backoff_max_delay",
        label: "429 退避上限（秒）",
        type: "number",
        default: 60.0,
        hint: "429 单次退避最长等待秒数。",
      },
      {
        key: "upload_rate_limit",
        label: "上传限速（MB/s）",
        type: "number",
        default: 0,
        hint: "0=关闭；>0 时上传吞吐压到该值，只限 oss2 分片。",
      },
      {
        key: "cross_transfer_backpressure_threshold",
        label: "上传背压阈值",
        type: "number",
        default: 2,
        hint: "达该值时暂停新下载，仅 organize_after_upload 开时生效",
      },
    ],
  },
]
