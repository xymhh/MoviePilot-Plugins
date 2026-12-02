// #46 §6：失败记录按 stage 分流到七页签的映射。
//
// 后端 stage 枚举（plugins.v3/cloudsubscribex/core/state.py 的 STAGES，
// 经 retry_index.py 原样带进失败记录）：
//   queued / searching / transferring / verifying / postprocessing / done
// 它是转存流水线阶段，不是七模块——没有 organize / strm / drive /
// channels 对应的值，postprocess.py 甚至把 stage 写成 ""，
// tg/monitor.py 的 failure_stage 也只有 "subscribe" / "postprocess" / ""。
// 因此分流只能做尽力映射 + 兜底，不能精确：
// - searching → 搜索页；
// - queued / done / "" / 未知值 → 订阅页（兜底，不丢记录）；
// - transferring / verifying → 下载页（转存）；
// - postprocessing → 整理页（后处理含 MP 整理；STRM 生成失败与整理失败
//   在同一 stage 里无法区分，随整理页走，见报告）；
// - 旧 mock/历史数据里的 "transfer" / "finalize" 也兼容映射。
// 精确分流（STRM/驱动/渠道各归其页）需后端给失败记录补 module /
// failure_stage 字段并让 /page_data 支持按模块筛选——后端改动，不在
// 本次纯前端范围内，已记为缺接口。

export const FAILURE_STAGE_TABS = Object.freeze({
  searching: "search",
  queued: "subscribe",
  transferring: "download",
  verifying: "download",
  postprocessing: "organize",
  done: "subscribe",
  // 兼容旧值（main.js 旧 mock 与历史数据）。
  transfer: "download",
  finalize: "organize",
});

export function failureTabOf(record) {
  const stage = String(record?.stage || "").trim();
  if (!stage) return "subscribe";
  return FAILURE_STAGE_TABS[stage] || "subscribe";
}

export function filterFailuresByTab(failures, tab) {
  const list = Array.isArray(failures) ? failures : [];
  return list.filter((record) => failureTabOf(record) === tab);
}
