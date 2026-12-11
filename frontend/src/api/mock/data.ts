/**
 * Sample data for the screens whose endpoints are not merged yet.
 * Names are plausible, numbers are invented: the app shows a notice wherever this data is used.
 */

import type {
  AdmissionResult,
  ExamScore,
  Goal,
  Opportunity,
  Organization,
  Outcome,
  PlanDiff,
  PlanStep,
  PlanVersion,
  Program,
  QuarantineItem,
  StepEdge,
  Strategy,
  SuggestedGoal,
} from '../types'

const DAY = 24 * 60 * 60 * 1000

export function isoDate(date: Date): string {
  return date.toISOString().slice(0, 10)
}

/** Monday of the week that starts `weeks` weeks after the week of `now`. */
export function monday(now: Date, weeks: number): Date {
  const start = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()))
  const weekday = (start.getUTCDay() + 6) % 7
  return new Date(start.getTime() + (weeks * 7 - weekday) * DAY)
}

export const organizations: Organization[] = [
  { id: 'org-cu', name: 'Центральный университет' },
  { id: 'org-itmo', name: 'ИТМО' },
  { id: 'org-hse', name: 'ВШЭ' },
  { id: 'org-mipt', name: 'МФТИ' },
  { id: 'org-sirius', name: 'НТУ «Сириус»' },
]

const programNames: [string, string][] = [
  ['Прикладная математика и информатика', '01.03.02'],
  ['Программная инженерия', '09.03.04'],
  ['Информатика и вычислительная техника', '09.03.01'],
  ['Искусственный интеллект и анализ данных', '09.03.03'],
]

export const programs: Program[] = organizations.flatMap((organization, orgIndex) =>
  programNames.map(([name, code], index) => {
    const base = 300 - orgIndex * 9 - index * 6
    return {
      id: `prog-${organization.id.slice(4)}-${index + 1}`,
      organization_id: organization.id,
      organization_name: organization.name,
      name,
      code,
      level: 'bachelor',
      is_active: true,
      tuition_price: 420_000 + orgIndex * 35_000 + index * 20_000,
      max_total_score: 300 + (orgIndex === 3 ? 100 : 0),
      admission_stats:
        // One program has no confirmed statistics: the screen must say "unknown", not zero.
        orgIndex === 4 && index === 3
          ? []
          : [
              { year: 2026, funding: 'budget', passing_score: base + (orgIndex === 3 ? 92 : -8), places: null },
              { year: 2026, funding: 'paid', passing_score: base + (orgIndex === 3 ? 40 : -58), places: null },
            ],
    } satisfies Program
  }),
)

/** What a sample opportunity gives, in the catalog's single format. */
function gives(type: Outcome['type'], extra: Partial<Outcome> = {}): Outcome {
  return {
    id: `outcome-${type}-${extra.subject ?? extra.skill_code ?? ''}`,
    type,
    condition: type === 'exam_100' || type === 'next_stage' ? 'prize_winner' : 'participation',
    confirm_min_score: null,
    skill_code: null,
    level: null,
    program_id: null,
    subject: null,
    points: null,
    next_opportunity_id: null,
    ...extra,
  }
}

function opportunity(
  id: string,
  kind: Opportunity['kind'],
  organization_name: string,
  title: string,
  extra: Partial<Opportunity> = {},
): Opportunity {
  return {
    id,
    kind,
    organization_id: `org-${organization_name}`,
    organization_name,
    title,
    url: null,
    audience_track: 'any',
    grade_min: null,
    grade_max: null,
    format: 'online',
    price: 0,
    hours_total: null,
    hours_per_week: null,
    starts_on: null,
    deadline_on: null,
    ends_on: null,
    status: 'published',
    is_stale: false,
    verified_at: null,
    requirements: [],
    outcomes: [],
    ...extra,
  }
}

export function sampleOpportunities(now: Date): Opportunity[] {
  const verified = new Date(now.getTime() - 2 * DAY).toISOString()
  const inWeeks = (weeks: number) => isoDate(new Date(monday(now, weeks).getTime() + 4 * DAY))
  const all = [
    opportunity('opp-olymp-inf', 'olympiad', 'Всероссийская олимпиада', 'Всероссийская олимпиада по информатике, школьный этап', {
      deadline_on: inWeeks(3),
      hours_per_week: 4,
      outcomes: [gives('next_stage')],
    }),
    opportunity('opp-olymp-hse', 'olympiad', 'ВШЭ', '«Высшая проба» по информатике, отборочный этап', {
      deadline_on: inWeeks(5),
      hours_per_week: 5,
      outcomes: [gives('exam_100', { subject: 'informatics' })],
    }),
    opportunity('opp-olymp-mipt', 'olympiad', 'МФТИ', 'Олимпиада «Физтех» по математике, отборочный этап', {
      deadline_on: inWeeks(6),
      hours_per_week: 5,
      outcomes: [gives('exam_100', { subject: 'math' })],
    }),
    opportunity('opp-olymp-itmo', 'olympiad', 'ИТМО', 'Олимпиада ИТМО по информатике, отборочный этап', {
      deadline_on: inWeeks(8),
      hours_per_week: 4,
      is_stale: true,
      outcomes: [gives('exam_100', { subject: 'informatics' })],
    }),
    opportunity('opp-course-algo', 'course', 'Т-Образование', 'Алгоритмы и структуры данных', {
      starts_on: inWeeks(1),
      deadline_on: inWeeks(1),
      hours_per_week: 4,
      hours_total: 64,
      outcomes: [gives('skill', { skill_code: 'algorithms', level: 2 })],
    }),
    opportunity('opp-course-python', 'course', 'Яндекс Лицей', 'Основы программирования на Python', {
      starts_on: inWeeks(2),
      deadline_on: inWeeks(2),
      hours_per_week: 4,
      hours_total: 96,
      outcomes: [gives('skill', { skill_code: 'python', level: 1 }), gives('certificate')],
    }),
    opportunity('opp-course-math', 'course', 'Сириус.Курсы', 'Математика для олимпиад: комбинаторика', {
      starts_on: inWeeks(1),
      deadline_on: inWeeks(2),
      hours_per_week: 3,
      hours_total: 36,
      outcomes: [gives('skill', { skill_code: 'olymp_math', level: 1 })],
    }),
    opportunity('opp-course-ege', 'course', 'Т-Образование', 'Подготовка к ЕГЭ по профильной математике', {
      starts_on: inWeeks(1),
      deadline_on: inWeeks(3),
      hours_per_week: 4,
      hours_total: 120,
      price: 4_900,
      outcomes: [gives('skill', { skill_code: 'math', level: 2 })],
    }),
    opportunity('opp-intern-tbank', 'internship', 'Т-Банк', 'Стажировка: разработчик бэкенда', {
      deadline_on: inWeeks(10),
      hours_per_week: 20,
      format: 'any',
      outcomes: [gives('portfolio')],
    }),
    opportunity('opp-intern-yandex', 'internship', 'Яндекс', 'Стажировка: разработчик интерфейсов', {
      deadline_on: inWeeks(12),
      hours_per_week: 20,
      format: 'any',
      outcomes: [gives('portfolio')],
    }),
    opportunity('opp-intern-vk', 'internship', 'VK', 'Стажировка: аналитик данных', {
      deadline_on: inWeeks(9),
      hours_per_week: 20,
      format: 'offline',
      requirements: [{ type: 'region', skill_code: null, min_level: null, value: { regions: ['Санкт-Петербург', 'Ленинградская область'] } }],
      outcomes: [gives('portfolio')],
    }),
    opportunity('opp-event-hack', 'event', 'Сбер', 'Хакатон для студентов колледжей', {
      deadline_on: inWeeks(4),
      hours_total: 30,
      outcomes: [gives('portfolio')],
    }),
  ]
  return all.map((item) => ({ ...item, verified_at: verified }))
}

interface StepSeed {
  id: string
  title: string
  kind: string
  opportunity_id?: string
  /** Weeks from now: start, end. */
  weeks: [number, number]
  hours: number
  /**
   * Whom the step serves: 'all' for every variant, a list of university indexes (in the goal's order)
   * for all their programs, or `{ only }` for the first chosen program of one university.
   */
  serves: 'all' | number[] | { only: number }
  deadline?: boolean
}

const universitySeeds: Record<string, StepSeed> = {
  diag: { id: 'step-diag', title: 'Пробный ЕГЭ: узнать стартовый уровень', kind: 'exam', weeks: [0, 1], hours: 6, serves: 'all', deadline: true },
  egeMath: { id: 'step-ege-math', title: 'Курс подготовки к ЕГЭ по профильной математике', kind: 'course', opportunity_id: 'opp-course-ege', weeks: [1, 24], hours: 96, serves: 'all' },
  // Own preparation: no catalog record behind it, so nobody knows the hours and there is no deadline.
  egeInf: { id: 'step-ege-inf', title: 'Подготовка к экзамену: информатика', kind: 'exam_prep', weeks: [0, 0], hours: 0, serves: 'all' },
  python: { id: 'step-python', title: 'Основы программирования на Python', kind: 'course', opportunity_id: 'opp-course-python', weeks: [1, 10], hours: 40, serves: 'all' },
  algo: { id: 'step-algo', title: 'Алгоритмы и структуры данных', kind: 'course', opportunity_id: 'opp-course-algo', weeks: [3, 14], hours: 48, serves: [0, 1, 2] },
  olympHse: { id: 'step-olymp-hse', title: '«Высшая проба» по информатике, отборочный этап', kind: 'olympiad', opportunity_id: 'opp-olymp-hse', weeks: [4, 5], hours: 10, serves: [0, 1], deadline: true },
  olympHseFinal: { id: 'step-olymp-hse-final', title: '«Высшая проба», заключительный этап', kind: 'olympiad', weeks: [14, 15], hours: 12, serves: [0, 1], deadline: true },
  olympItmo: { id: 'step-olymp-itmo', title: 'Олимпиада ИТМО по информатике, отборочный этап', kind: 'olympiad', opportunity_id: 'opp-olymp-itmo', weeks: [7, 8], hours: 8, serves: { only: 1 }, deadline: true },
  olympMipt: { id: 'step-olymp-mipt', title: 'Олимпиада «Физтех» по математике, отборочный этап', kind: 'olympiad', opportunity_id: 'opp-olymp-mipt', weeks: [5, 6], hours: 10, serves: { only: 2 }, deadline: true },
  internal: { id: 'step-internal', title: 'Тренировочные варианты вступительного испытания вуза', kind: 'task', weeks: [16, 20], hours: 16, serves: { only: 0 } },
  trial: { id: 'step-trial', title: 'Пробный ЕГЭ по трём предметам', kind: 'exam', weeks: [18, 19], hours: 12, serves: 'all', deadline: true },
  ege: { id: 'step-ege', title: 'ЕГЭ: математика, информатика, русский язык', kind: 'exam', weeks: [25, 27], hours: 12, serves: 'all', deadline: true },
}

const internshipSeeds: Record<string, StepSeed> = {
  python: { id: 'step-python', title: 'Основы программирования на Python', kind: 'course', opportunity_id: 'opp-course-python', weeks: [0, 6], hours: 36, serves: 'all' },
  algo: { id: 'step-algo', title: 'Алгоритмы и структуры данных', kind: 'course', opportunity_id: 'opp-course-algo', weeks: [2, 9], hours: 40, serves: 'all' },
  project: { id: 'step-project', title: 'Учебный проект для портфолио', kind: 'project', weeks: [4, 9], hours: 30, serves: 'all' },
  hack: { id: 'step-hack', title: 'Хакатон для студентов колледжей', kind: 'event', opportunity_id: 'opp-event-hack', weeks: [3, 4], hours: 30, serves: 'all', deadline: true },
  resume: { id: 'step-resume', title: 'Резюме и ссылка на портфолио', kind: 'task', weeks: [8, 9], hours: 4, serves: 'all' },
  apply: { id: 'step-apply', title: 'Заявка и тестовое задание', kind: 'internship', weeks: [9, 10], hours: 10, serves: 'all', deadline: true },
  interview: { id: 'step-interview', title: 'Собеседование', kind: 'internship', weeks: [11, 12], hours: 6, serves: 'all', deadline: true },
}

interface StrategySeed {
  strategy: Strategy
  summary: string
  risk: string
  money: number
  conditional?: string[]
  steps: StepSeed[]
  edges: [string, string, StepEdge['reason']][]
}

const u = universitySeeds
const universityStrategies: StrategySeed[] = [
  {
    strategy: 'exams',
    summary: 'Через ЕГЭ: ровная подготовка по трём предметам без олимпиад.',
    risk: 'Всё решает один экзамен в конце. Запасного пути, если балл окажется ниже проходного, нет',
    money: 4_900,
    steps: [u.diag!, u.egeMath!, u.egeInf!, u.python!, u.internal!, u.trial!, u.ege!],
    edges: [
      ['step-diag', 'step-ege-math', 'requirement'],
      ['step-diag', 'step-ege-inf', 'requirement'],
      ['step-python', 'step-ege-inf', 'requirement'],
      ['step-ege-math', 'step-trial', 'requirement'],
      ['step-ege-inf', 'step-trial', 'requirement'],
      ['step-ege-math', 'step-internal', 'requirement'],
      ['step-trial', 'step-ege', 'next_stage'],
    ],
  },
  {
    strategy: 'olympiads',
    summary: 'Через олимпиады: диплом заменяет балл по предмету на 100 сразу в нескольких вузах.',
    risk: 'Диплом получают немногие. Если олимпиады не сложатся, времени на ЕГЭ останется меньше',
    money: 0,
    conditional: ['Льгота за «Высшую пробу» в 2027 году пока не подтверждена: правила приёма ещё не опубликованы'],
    steps: [u.python!, u.algo!, u.olympHse!, u.olympHseFinal!, u.olympItmo!, u.olympMipt!, u.ege!],
    edges: [
      ['step-python', 'step-algo', 'requirement'],
      ['step-algo', 'step-olymp-hse', 'requirement'],
      ['step-algo', 'step-olymp-itmo', 'requirement'],
      ['step-olymp-hse', 'step-olymp-hse-final', 'next_stage'],
      ['step-olymp-hse-final', 'step-ege', 'requirement'],
      ['step-olymp-mipt', 'step-ege', 'requirement'],
    ],
  },
  {
    strategy: 'combined',
    summary: 'Комбинированный: одна олимпиада с льготой в двух вузах и подготовка к ЕГЭ как основа.',
    risk: 'Нагрузка выше, чем в других вариантах. Зато неудача на олимпиаде не ломает план',
    money: 4_900,
    steps: [u.diag!, u.python!, u.egeMath!, u.algo!, u.olympHse!, u.olympHseFinal!, u.olympItmo!, u.trial!, u.ege!],
    edges: [
      ['step-diag', 'step-ege-math', 'requirement'],
      ['step-python', 'step-algo', 'requirement'],
      ['step-algo', 'step-olymp-hse', 'requirement'],
      ['step-algo', 'step-olymp-itmo', 'requirement'],
      ['step-olymp-hse', 'step-olymp-hse-final', 'next_stage'],
      ['step-ege-math', 'step-trial', 'requirement'],
      ['step-trial', 'step-ege', 'next_stage'],
      ['step-olymp-hse-final', 'step-ege', 'requirement'],
    ],
  },
]

const i = internshipSeeds
const internshipStrategies: StrategySeed[] = [
  {
    strategy: 'combined',
    summary: 'Курсы и свой проект: к заявке будет что показать.',
    risk: 'Проект требует самостоятельности. Если затянуть, заявка уйдёт без него',
    money: 0,
    steps: [i.python!, i.algo!, i.project!, i.resume!, i.apply!, i.interview!],
    edges: [
      ['step-python', 'step-algo', 'requirement'],
      ['step-python', 'step-project', 'requirement'],
      ['step-project', 'step-resume', 'requirement'],
      ['step-algo', 'step-apply', 'requirement'],
      ['step-resume', 'step-apply', 'requirement'],
      ['step-apply', 'step-interview', 'next_stage'],
    ],
  },
  {
    strategy: 'custom',
    summary: 'Быстрый путь: хакатон вместо своего проекта.',
    risk: 'Меньше практики перед тестовым заданием. Результат хакатона зависит от команды',
    money: 0,
    steps: [i.python!, i.hack!, i.resume!, i.apply!, i.interview!],
    edges: [
      ['step-python', 'step-hack', 'requirement'],
      ['step-hack', 'step-resume', 'requirement'],
      ['step-resume', 'step-apply', 'requirement'],
      ['step-apply', 'step-interview', 'next_stage'],
    ],
  },
]

function variantIdsFor(goal: Goal, serves: StepSeed['serves']): string[] {
  if (serves === 'all') return goal.variants.map((variant) => variant.id)
  // A university is identified by the first part of the variant label; the seed lists university indexes.
  const university = (label: string) => label.split(' · ')[0]
  const universities = [...new Set(goal.variants.map((variant) => university(variant.label)))]
  if (!Array.isArray(serves)) {
    const first = goal.variants.find((variant) => university(variant.label) === universities[serves.only])
    return first ? [first.id] : []
  }
  const wanted = new Set(serves.map((index) => universities[index]).filter(Boolean))
  return goal.variants.filter((variant) => wanted.has(university(variant.label))).map((variant) => variant.id)
}

/** Builds the proposed strategies for a goal. Stands in for the agent until its module is merged. */
export function buildStrategies(goal: Goal, now: Date): PlanVersion[] {
  // "Try different things" has no variants to serve: one route of the first light steps.
  const exploring = goal.type === 'exploration'
  const seeds = exploring ? universityStrategies.slice(0, 1) : goal.type === 'internship' ? internshipStrategies : universityStrategies
  return seeds.map((seed, index) => {
    const steps: PlanStep[] = seed.steps
      .map((step) => {
        const serves = variantIdsFor(goal, step.serves)
        const end = monday(now, step.weeks[1])
        return {
          id: step.id,
          opportunity_id: step.opportunity_id ?? null,
          kind: step.kind,
          title: step.title,
          status: 'planned' as const,
          week_start: isoDate(monday(now, step.weeks[0])),
          week_end: isoDate(end),
          deadline_on: step.deadline ? isoDate(new Date(end.getTime() + 4 * DAY)) : null,
          hours_planned: step.hours,
          priority: serves.length,
          serves_variant_ids: serves,
          result: null,
          result_score: null,
          result_comment: null,
          actual_hours: null,
          feedback: null,
          completed_at: null,
        }
      })
      // A step that serves none of the chosen universities has no place in the plan.
      .filter((step) => (exploring ? step.kind !== 'exam_prep' : step.serves_variant_ids.length > 0))
    const ids = new Set(steps.map((step) => step.id))
    const edges = seed.edges
      .filter(([from, to]) => ids.has(from) && ids.has(to))
      .map(([from_step_id, to_step_id, reason]) => ({ from_step_id, to_step_id, reason }))
    const totalHours = steps.reduce((sum, step) => sum + step.hours_planned, 0)
    const weeks = Math.max(1, ...seed.steps.map((step) => step.weeks[1]))
    return {
      id: `version-${index + 1}`,
      goal_id: goal.id,
      number: index + 1,
      strategy: exploring ? 'custom' : seed.strategy,
      status: 'proposed',
      feasibility: seed.conditional ? 'conditional' : 'confirmed',
      summary: seed.summary,
      metrics: {
        hours_per_week: Math.max(1, Math.round(totalHours / weeks) + (seed.strategy === 'combined' ? 2 : 0)),
        hours_unknown: steps.filter((step) => step.kind === 'exam_prep').map((step) => step.id),
        money: seed.money,
        risk: seed.risk,
        unconfirmed_facts: seed.conditional ?? [],
      },
      steps,
      edges,
      diff: null,
      based_on_number: null,
    } satisfies PlanVersion
  })
}

/**
 * Builds a replan proposal on top of the accepted version: one deadline moves, one step is added,
 * finished steps stay. Stands in for the replanning pipeline.
 */
export function buildReplan(accepted: PlanVersion, number: number, reason: string, now: Date): PlanVersion {
  const open = accepted.steps.filter((step) => step.status === 'planned' || step.status === 'in_progress')
  const moved = open.find((step) => step.deadline_on !== null)
  const changed: PlanDiff['changed'] = []
  let steps = accepted.steps.map((step) => ({ ...step }))
  const edges = [...accepted.edges]

  if (moved?.deadline_on) {
    const earlier = isoDate(new Date(new Date(moved.deadline_on).getTime() - 14 * DAY))
    steps = steps.map((step) => (step.id === moved.id ? { ...step, deadline_on: earlier } : step))
    changed.push({ step_id: moved.id, title: moved.title, kind: 'moved', before: moved.deadline_on, after: earlier })
  }
  const anchor = open.at(-1)
  if (anchor && !steps.some((step) => step.id === 'step-extra')) {
    const start = monday(now, 2)
    steps.push({
      id: 'step-extra',
      opportunity_id: null,
      kind: 'task',
      title: 'Разбор новых правил и тренировочный вариант',
      status: 'planned',
      week_start: isoDate(start),
      week_end: isoDate(monday(now, 3)),
      deadline_on: null,
      hours_planned: 6,
      priority: anchor.serves_variant_ids.length,
      serves_variant_ids: anchor.serves_variant_ids,
      result: null,
      result_score: null,
      result_comment: null,
      actual_hours: null,
      feedback: null,
      completed_at: null,
    })
    edges.push({ from_step_id: 'step-extra', to_step_id: anchor.id, reason: 'requirement' })
    changed.push({ step_id: 'step-extra', title: 'Разбор новых правил и тренировочный вариант', kind: 'added', before: null, after: '6 часов' })
  }
  const changedIds = new Set(changed.map((item) => item.step_id))
  return {
    ...accepted,
    id: `version-${number}`,
    number,
    status: 'proposed',
    summary: 'Новая версия маршрута после изменения условий.',
    steps,
    edges,
    based_on_number: accepted.number,
    diff: {
      reason,
      source_url: null,
      changed,
      kept: accepted.steps
        .filter((step) => !changedIds.has(step.id))
        .map((step) => ({ step_id: step.id, title: step.title, status: step.status })),
    },
  }
}

export function suggestGoals(liked: Opportunity[]): SuggestedGoal[] {
  const likesInternships = liked.some((item) => item.kind === 'internship')
  const goals: SuggestedGoal[] = [
    {
      id: 'suggest-university',
      type: 'university',
      title: 'Поступить на программу по анализу данных',
      duration: 'Полтора года до поступления',
      hours_per_week: 8,
      key_steps: ['Python и алгоритмы', 'Одна олимпиада с льготой', 'ЕГЭ по математике и информатике'],
      program_ids: ['prog-itmo-4', 'prog-hse-4', 'prog-cu-4'],
      opportunity_id: null,
      total_hours: 620,
      steps_with_unknown_hours: 2,
      why: 'Ты отмечал курсы по Python и анализу данных',
    },
    {
      id: 'suggest-olymp',
      type: 'university',
      title: 'Поступить на программную инженерию через олимпиады',
      duration: 'Полтора года до поступления',
      hours_per_week: 10,
      key_steps: ['Алгоритмы и структуры данных', '«Высшая проба» и олимпиада ИТМО', 'ЕГЭ для подтверждения льготы'],
      program_ids: ['prog-hse-2', 'prog-itmo-2'],
      opportunity_id: null,
      total_hours: 780,
      steps_with_unknown_hours: 2,
      why: 'Тебе интересны олимпиады по программированию',
    },
    {
      id: 'suggest-internship',
      type: 'internship',
      title: 'Попасть на стажировку разработчиком',
      duration: 'Три месяца до заявки',
      hours_per_week: 9,
      key_steps: ['Python', 'Проект в портфолио', 'Заявка и тестовое задание'],
      program_ids: [],
      opportunity_id: 'opp-intern-tbank',
      total_hours: 110,
      steps_with_unknown_hours: 0,
      why: null,
    },
  ]
  return likesInternships ? [goals[2]!, goals[0]!, goals[1]!] : goals
}

export function sampleQuarantine(now: Date): QuarantineItem[] {
  const check = (problems: string[] = []) => ({ passed: problems.length === 0, problems })
  const item = (id: string, title: string, hoursAgo: number, checks: QuarantineItem['checks'], excerpt: string | null): QuarantineItem => ({
    id,
    opportunity_id: `opp-${id}`,
    version: 2,
    title,
    organization_name: 'Пример',
    source_url: 'https://example.org/source',
    is_new_record: false,
    created_at: new Date(now.getTime() - hoursAgo * 60 * 60 * 1000).toISOString(),
    checks,
    diff: null,
    snapshot: {},
    source_excerpt: excerpt,
  })
  return [
    item(
      'quarantine-1',
      'Олимпиада ИТМО по информатике, отборочный этап',
      5,
      {
        grounding: check(),
        agreement: check(['Два прогона извлечения дали разные даты']),
        sanity: check(['Дедлайн сдвинулся больше чем на год']),
        provenance: check(),
        passed: false,
        dropped: [],
      },
      'Регистрация участников открыта до 15 января',
    ),
    item(
      'quarantine-2',
      'Основы программирования на Python',
      26,
      { grounding: check(['Значение «96 часов» не найдено в тексте страницы']), agreement: check(), sanity: check(), provenance: check(), passed: false, dropped: [] },
      null,
    ),
  ]
}

const SAMPLE_SUBJECTS = ['math', 'informatics', 'russian']
const SAMPLE_MINIMUM = 40

/**
 * The sample admission count for one program: three exams, the freshest score of each subject,
 * a total only when all three are known. The real rules live in the backend's planning module.
 */
export function sampleAdmission(program: Program, scores: ExamScore[], fundings: ('budget' | 'paid')[]): AdmissionResult {
  const subjects = SAMPLE_SUBJECTS.map((subject) => {
    const known = scores.findLast((score) => score.subject === subject)
    return {
      subject,
      exam_kind: 'ege',
      choice_group: null,
      score: known?.score ?? null,
      basis: known?.kind ?? null,
      min_score: SAMPLE_MINIMUM,
      passes_minimum: known ? known.score >= SAMPLE_MINIMUM : null,
    }
  })
  const missing = subjects.filter((line) => line.score === null).map((line) => line.subject)
  const low = subjects.filter((line) => line.passes_minimum === false).map((line) => line.subject)
  const total = missing.length === 0 ? subjects.reduce((sum, line) => sum + (line.score ?? 0), 0) : null
  return {
    program_id: program.id,
    total,
    max_total_score: program.max_total_score,
    rules_year: 2026,
    admission_year: 2027,
    rules_confirmed: false,
    subjects,
    extra_points: 0,
    without_exams: false,
    problems: [
      ...(missing.length > 0 ? [{ reason: 'missing_score' as const, subjects: missing, exam_kind: 'ege' }] : []),
      ...(low.length > 0 ? [{ reason: 'below_minimum' as const, subjects: low, exam_kind: 'ege' }] : []),
    ],
    benefits: [],
    comparisons: fundings.map((funding) => {
      const stat = program.admission_stats.find((item) => item.funding === funding && item.passing_score !== null)
      const passing = stat?.passing_score ?? null
      const gap = total !== null && passing !== null ? total - passing : null
      const reasons = [
        ...(passing === null ? (['passing_score_unknown'] as const) : []),
        ...(low.length > 0 ? (['below_minimum'] as const) : []),
        ...(gap !== null && gap < 0 ? (['below_passing'] as const) : []),
      ]
      return {
        funding,
        verdict: total === null || passing === null ? ('unknown' as const) : reasons.length > 0 ? ('fails' as const) : ('passes' as const),
        passing_score: passing,
        passing_year: stat?.year ?? null,
        gap,
        reasons,
      }
    }),
  }
}
