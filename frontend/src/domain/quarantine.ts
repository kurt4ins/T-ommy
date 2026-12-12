import type { QuarantineItem } from '../api/types'

const checkLabels: Record<string, string> = {
  grounding: 'Значения не найдены в тексте страницы',
  agreement: 'Два прогона извлечения разошлись',
  sanity: 'Не прошли правила здравого смысла',
  provenance: 'Нет ссылки на источник или даты проверки',
}

/** The automatic checks an extraction failed, with what exactly went wrong. */
export function failedChecks(checks: QuarantineItem['checks']): { name: string; problems: string[] }[] {
  return Object.keys(checkLabels).flatMap((key) => {
    const check = checks[key] as { passed?: boolean; problems?: unknown } | undefined
    if (!check || check.passed !== false) return []
    const problems = Array.isArray(check.problems) ? check.problems.filter((item): item is string => typeof item === 'string') : []
    return [{ name: checkLabels[key]!, problems }]
  })
}
