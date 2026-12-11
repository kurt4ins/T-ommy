import { useState } from 'react'

import { searchRegions } from '../../domain/regions'
import { Choice, Field } from '../../ui'

/**
 * The region, picked from the whole list of the country's regions. The person types the start of the
 * name or a city, and the matching regions appear below; before anything is typed, the popular ones.
 */
export function RegionPicker({ value, onChange }: { value: string | null; onChange: (region: string) => void }) {
  const [query, setQuery] = useState('')
  const matches = searchRegions(query)
  // The region already chosen stays in sight while the person looks for another one.
  const shown = value && !matches.some((match) => match.region === value) ? [{ region: value, via: null }, ...matches] : matches
  const typed = query.trim().length > 0
  return (
    <>
      <Field
        label="Найди свой регион"
        placeholder="Начни вводить: Свердловская, Казань…"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        onKeyDown={(event) => {
          // Enter takes the best match instead of sending the step half-answered.
          if (event.key !== 'Enter') return
          event.preventDefault()
          if (matches[0]) onChange(matches[0].region)
        }}
        autoComplete="off"
        enterKeyHint="done"
      />
      {typed && matches.length === 0 ? (
        <p className="muted">Такого региона не нашлось. Проверь написание или введи свой город.</p>
      ) : (
        <Choice
          legend={typed ? 'Нашлось' : 'Часто выбирают'}
          columns={2}
          marks
          value={value}
          onChange={onChange}
          options={shown.map((match) => ({ value: match.region, label: match.region, hint: match.via ?? undefined }))}
        />
      )}
    </>
  )
}
