# Component inventory and ownership

Use React/TypeScript, Tailwind, shadcn/ui + Radix primitives, Lucide. React Flow + ELK for roadmap. Motion optional progressive enhancement; Storybook P1/dev-only, not a blocking P0 dependency. Lead pins versions and checks license/compatibility. Design tokens and copy rules mandatory. Build reusable primitives rather than custom CSS per screen.

| Component | Required variants / behavior | Priority |
|---|---|---|
| Button, IconButton, Link | primary/secondary/ghost/danger, hover/focus/disabled/loading; icon-only has aria-label | P0 |
| Input, Select, Textarea, Combobox, Checkbox, Radio, Slider, Chip | label, hint, invalid, disabled; keyboard; ±5 exam simulation controls | P0 |
| Header, Sidebar, Tabs, Breadcrumbs | current section, responsive navigation | P0 |
| Card, Badge, Tooltip, Table, ProgressBar | unknown values, explicit status, overflow; no invented metrics | P0 |
| Toast, Alert, Skeleton, Spinner, EmptyState | loading/error/empty/stale/conditional/no-route; retry and next action | P0 |
| Dialog, Drawer, Popover, Dropdown | focus trap/restore; proposal confirmation, inspector | P0 |
| UniversityCard, CourseCard, OlympiadCard, InternshipCard, ProjectCard | name/type, provider, requirements, cost/effort if known, evidence link and date; details/add proposal | P0 |
| ScoreChart, ComparisonTable, ScenarioControls | year, scale, source, conditional/conflict; no acceptance probability | P0 |
| RoadmapCanvas, RoadmapNode, RoadmapEdge, MiniMap, Inspector, ListView | see graph spec | P0 |
| Stepper, Calendar, NotificationList | onboarding and week planner | P1 |
| ChatMessage, RecommendationCard, SourceCitation, SuggestedAction | bounded assistant; no automatic high-risk writes | P2 (SourceCitation P0) |

Card example: educational program name + university + year and historical score (or unavailable) + requirements/status + detail action. No fake availability, progress or estimated time. Separate historical observations from current admission eligibility. Shared actions count once. Components need default, empty, long Cyrillic text, unknown, error and keyboard test cases. See [visual tokens](DESIGN_SYSTEM.md), [copy](TONE_OF_VOICE.md), [graph](../spec.md).
