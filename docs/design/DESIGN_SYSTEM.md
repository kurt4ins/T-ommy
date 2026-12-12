# T-Navigator — дизайн-система (P0)

Основа: предоставленный текст «T-Navigator — дизайн-система и Tone of Voice», публичные референсы [Т-Образование](https://education.tbank.ru/), [Т-Карьера](https://www.tbank.ru/career/), [Т-Банк](https://www.tbank.ru/), [Т—Ж](https://t-j.ru/), [Taiga UI](https://taiga-ui.dev/). Это собственная реконструкция, не официальный UI Kit и не заявление об аффилированности. Taiga UI (Angular) — референс, не зависимость React. Не использовать закрытые шрифты или логотипы без прав. Inter Cyrillic с локальным fallback system-ui. Только light theme в MVP.

## Tokens
Единственный источник значений — [tokens.css](../../frontend/src/styles/tokens.css). Подключить в frontend/src/styles/tokens.css и маппировать на Tailwind/shadcn theme; не копировать HEX в компоненты. Брендовый жёлтый #FFDD2D для основного действия, hover #FCC521; фон #F6F7F8, карточка #FFFFFF, текст #333333, вторичный #696F78, ссылки #336FEE, success #2A9D62, error #D93643. Дополнительные dark text-on-light variants для контраста заданы отдельно. Не использовать белый текст на жёлтой кнопке. Семантика не только цветом: статус + текст/иконка/форма. WCAG AA: обычный текст >=4.5:1, крупный >=3:1, существенные границы/фокус >=3:1; проверить реальные пары цветов. 

| Typography | size / line height / weight |
|---|---|
| Display | 48/56/700 |
| H1 | 36/44/700 |
| H2 | 28/36/600 |
| H3 | 20/28/600 |
| Body | 16/24/400 |
| Caption | 13/18/400 |

4px grid: 4,8,12,16,24,32,48,64. Controls radius 12; cards 20–24; large panels 24–32. Buttons height 40/48/56; content width 1200–1280 (graph canvas exception, fills available workspace); subtle shadow only overlays. Motion 150–250ms, disable nonessential animations with prefers-reduced-motion. Responsive typography at <768px: H1 28, display 36. No neon, glassmorphism, gratuitous gradients, decorative AI icons, badges or large marketing hero on authenticated dashboard.

## Shell
Desktop sidebar 224px (190px below 1100), main area max 1280 except roadmap, contextual inspector 360px (proposed defaults); header contains page title, profile and notifications. Mobile <768: bottom tab bar instead of the sidebar, inspector as sheet, persistent accessible list/graph toggle. Keyboard navigation, focus restore on dialog/drawer close, 44px touch targets or equivalent spacing. No fixed widths that overflow mobile; tables can scroll within container.

Screens: dashboard (next action + goal + progress), roadmap, catalog, admissions portfolio and scenario compare, profile, achievements, calendar. P0 includes required profile/catalog/roadmap/portfolio/proposal screens, P1 enhancements per roadmap; full assistant P2. Avoid duplicate controls and competing yellow primary actions within same panel.

[Components](COMPONENTS.md) · [Roadmap](../spec.md) · [Tone](TONE_OF_VOICE.md).
