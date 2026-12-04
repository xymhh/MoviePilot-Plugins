// 3.8.1：复刻主题（styles/csx-theme.css）进联邦图的唯一入口。
// 3.8.0 的教训：主题只被 main.js（本地预览入口）import，生产构建时
// 它落在 index 入口 chunk 的 CSS 里，remoteEntry 从不引用——线上
// 所有 .csx-* 类全无样式（毛玻璃/光晕/徽章/按钮/双层卡一并失效）。
// 本模块被 5 个联邦暴露入口（AppPage / AppPageDashboard /
// AppPageChannels / AppPageTgMonitor / Config）导入，构建后主题 CSS
// 随暴露 chunk 下发；main.js 的 import 保留（本地预览 + 旧测断言）。
// 注意：主题选择器不得含 html[/body/:root 开头的部分——vite 的
// PostCSS vuetify-filter 会整条删掉这类规则（暗色覆盖曾因此丢失）。
// 3.9.8：原型类（.window/.topbar/.card/.btn/.badge/.tile/.dock 等）
// 同样只在 main.js 里被 import，联邦图里没有——
// 首页/工作台壳改用原型类后，生产构建会再次出现“本地有样式、线上
// 全无样式”。因此这里按 main.js 同一顺序补上两层：
// csx-prototype.css 在前、csx-theme.css 最后，不得颠倒。
// 3.9.10（D lane）：Tailwind 已下线（tailwind.css / tailwind.config.js
// 与 postcss 链一并删除）；自研 CSS 不依赖 Tailwind 提供的任何类或
// apply 指令——删 import 后样式不变。引入顺序即 csx-prototype.css →
// csx-theme.css。
import "./styles/csx-prototype.css";
import "./styles/csx-theme.css";

export default true;
