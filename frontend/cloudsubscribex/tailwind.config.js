/**
 * CSX 3.9.8 — Tailwind CSS v3 配置（Vite 5 兼容）。
 *
 * Token 唯一来源：复刻原型
 * `~/workspace/goals/moviepilot-plugin-development/files/csx-fu-ke-yuan-xing/csx-fu-ke-yuan-xing.html`
 * 第 2 个 <style> 块里的 `:root` 变量（浅色档）与
 * `@media (prefers-color-scheme: dark)` 里的 `:root` 变量（深色档）。
 * 禁止用 Tailwind 默认色板冒充原型色：颜色只用 `csx-*` 命名空间，
 * 工具类写作 `bg-csx-blue` / `text-csx-ink-blue` 等。
 *
 * 两档 token 的接线方式：
 * - 浅色档变量定义在 `src/styles/csx-prototype.css` 的 `.csx-scope` 上，
 *   深色档变量定义在同文件的 `@media (prefers-color-scheme: dark)` 里
 *   的 `.csx-scope` 上（原型 `:root` 改挂 `.csx-scope` 的原因见该文件头）。
 * - 本配置的颜色值全部写成 `var(--…)` 引用，不写死 hex：
 *   工具类在浅色/深色下自动跟随原型第二套 token 翻转。
 *   代价：`csx-*` 颜色不支持 Tailwind 的 `/opacity` 修饰
 *   （如 `bg-csx-blue/50` 无效）；要半透明请用原型 rgba 或任意值写法。
 *
 * 深色档（原型原文，一字未改，仅作备查；生效处在 csx-prototype.css）：
 *   --ink-blue:#7dd3fc; --pink-ink:#f9a8c9;
 *   --bg:#0b1220; --card:#16202f; --text:#f1f5f9;
 *   --text2:rgba(241,245,249,.66); --text3:rgba(241,245,249,.44);
 *   --tray:rgba(91,207,250,.08); --inset:rgba(255,255,255,.06);
 *   --hair:rgba(255,255,255,.12); --hair2:rgba(255,255,255,.07);
 *   --card-shadow:0 1px 2px rgba(0,0,0,.4),0 10px 26px -12px rgba(0,0,0,.6);
 *   --glass:rgba(11,18,32,.66); --field-bg:#0e1624;
 *   --seg-bg:rgba(255,255,255,.08);
 * （其余变量深色档沿用浅色值：--blue/--blue-strong/--pink/--pink2/
 *   --green/--amber/--red 不变。）
 *
 * 联邦 CSS 门禁相关（见 vite.config.js 的 vuetify-filter 与
 * .github/scripts/check_federation_css.py）：
 * - preflight 关闭：原型 CSS 自己管基础样式，Tailwind 不得输出全局 reset。
 * - important 用选择器策略挂在 `.csx-scope` 上：全部工具类只在插件
 *   根容器内生效，形状为 `.csx-scope .bg-csx-blue{…!important}`，
 *   不产生裸 html/body/:root/* 规则。`.csx-scope` 是各联邦组件根节点
 *   已有的类（AppPage/Config/Dashboard 等），无需改业务组件。
 * - darkMode 保持默认 'media'，与原型 prefers-color-scheme 一致。
 */

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{vue,js,ts}"],
  darkMode: "media",
  // 联邦门禁：工具类限定在 .csx-scope 内；preflight 关闭。
  important: ".csx-scope",
  corePlugins: {
    preflight: false,
  },
  theme: {
    extend: {
      colors: {
        csx: {
          // 原型 :root 变量（浅色档），一律 var 引用，深色自动跟随。
          blue: "var(--blue)",
          "blue-strong": "var(--blue-strong)",
          "ink-blue": "var(--ink-blue)",
          pink: "var(--pink)",
          pink2: "var(--pink2)",
          "pink-ink": "var(--pink-ink)",
          green: "var(--green)",
          amber: "var(--amber)",
          red: "var(--red)",
          bg: "var(--bg)",
          card: "var(--card)",
          text: "var(--text)",
          text2: "var(--text2)",
          text3: "var(--text3)",
          tray: "var(--tray)",
          inset: "var(--inset)",
          hair: "var(--hair)",
          hair2: "var(--hair2)",
          glass: "var(--glass)",
          field: "var(--field-bg)",
          seg: "var(--seg-bg)",
        },
      },
      fontFamily: {
        // 原型 body / .mono 字体栈，一字未改。
        sans: [
          "-apple-system",
          "BlinkMacSystemFont",
          '"SF Pro Text"',
          '"PingFang SC"',
          '"Microsoft YaHei"',
          '"Segoe UI"',
          "sans-serif",
        ],
        mono: ["ui-monospace", '"SF Mono"', "Menlo", "Consolas", "monospace"],
      },
      borderRadius: {
        // 原型：window 22px / control 11px / pill 999px；另补 csx-theme 的 bezel/card。
        window: "22px",
        bezel: "18px",
        card: "14px",
        control: "11px",
        pill: "999px",
      },
      boxShadow: {
        // card 用 var(--card-shadow)，深色档自动翻转；window 取原型 .window 的阴影。
        // 工具类是 shadow-card / shadow-window（注意：shadow-csx-* 是阴影“颜色”
        // 工具类，如 shadow-csx-card = 阴影色 var(--card)，不要混用）。
        card: "var(--card-shadow)",
        window: "0 24px 60px -24px rgba(3,105,161,.35), 0 2px 8px rgba(15,23,42,.08)",
      },
      backdropBlur: {
        // Tailwind 会在值外再包一层 blur(...)，所以这里只写 22px；
        // saturate(170%) 另由 backdrop-saturate-[170%] 提供，两类合用：
        // class="backdrop-blur-glass backdrop-saturate-[170%]"。
        glass: "22px",
      },
    },
  },
  // 烟囱测试种子：业务组件尚未使用 Tailwind 类之前，先让调色板工具类
  // 确实进 dist，证明管线通。移植工在组件里写类名后按需生成，safelist
  // 只是兜底，不依赖它出样式。
  safelist: [
    { pattern: /^(bg|text|border|ring|divide|from|via|to)-csx-/ },
    // 非颜色 token 的烟囱种子：证明 shadow/backdropBlur 配置确实能编译出工具类。
    "shadow-card",
    "shadow-window",
    "backdrop-blur-glass",
    "backdrop-saturate-[170%]",
  ],
}
