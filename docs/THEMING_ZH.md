# Amadeus-L Plus 主题皮肤开发指南

Amadeus-L Plus 的界面配色完全由 CSS 自定义变量（`body[data-theme="..."]` 和 `body[data-worldline="..."]`）驱动，**零硬编码组件修改**即可新增皮肤。

## 1. 内置主题

在左上角 **辉光管菜单** 中可一键切换：

| Theme ID | 名称 | 风格 |
| :--- | :--- | :--- |
| `lab-amber` | Lab 琥珀（默认） | 深石墨底 + 温暖琥珀点缀 |
| `cyber-blue` | 赛博冰蓝 | 深海蓝黑底 + 冷冽青蓝辉光 |
| `paper-night` | 夜间纸感 | 低对比柔和暖灰底 + 护眼阅读感 |

用户选择保存在 `localStorage["amadeus.theme"]`，世界线配色保存在 `localStorage["amadeus.worldline"]`（`alpha` / `beta` / `sg`）。

## 2. 核心 CSS 变量清单

新增皮肤时，只需在 `frontend/src/amadeus-theme.css` 末尾追加一个 `body[data-theme="<id>"]` 块，覆盖以下变量即可：

```css
body[data-theme="my-theme"] {
  /* 主背景与层级 */
  --am-bg: #0a0c10;
  --am-bg-elevated: #12151c;
  --am-bg-hover: rgba(255, 255, 255, 0.06);

  /* 文字色 */
  --am-ink: #edf1f7;
  --am-ink-muted: #9aa5b5;

  /* 边框 */
  --am-border: rgba(255, 255, 255, 0.09);
  --am-border-strong: rgba(255, 255, 255, 0.16);

  /* 主强调色（按钮、气泡左竖条、辉光管联动） */
  --am-accent: #52b7e8;
  --am-accent-bright: #8ad6fa;
  --am-accent-soft: rgba(82, 183, 232, 0.14);
  --am-accent-border: rgba(82, 183, 232, 0.36);
}
```

## 3. 注册到菜单（可选）

打开 `frontend/src/components/AmadeusCallOverlay.tsx`，在 `THEMES` 数组里加上一项：

```ts
{ id: "my-theme", label: "我的皮肤" }
```

然后在 `frontend/` 目录运行：

```bash
npm run build
```

欢迎提交 PR 分享你的原创主题皮肤！
