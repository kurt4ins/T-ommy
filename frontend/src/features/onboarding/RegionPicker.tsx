import { ChevronDown } from 'lucide-react'
import { useId, useState } from 'react'

import { searchRegions } from '../../domain/regions'

/**
 * The region as a drop-down list of all the country's regions that can be typed into: the list narrows
 * to the regions whose name, or a big city of which, starts with what is typed.
 */
export function RegionPicker({ value, onChange }: { value: string | null; onChange: (region: string) => void }) {
  const id = useId()
  // What is typed; null while the field shows the chosen region.
  const [query, setQuery] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const matches = searchRegions(query ?? '')

  function choose(region: string) {
    onChange(region)
    setQuery(null)
    setOpen(false)
  }

  function move(to: number) {
    const next = Math.max(0, Math.min(matches.length - 1, to))
    setActive(next)
    document.getElementById(`${id}-option-${next}`)?.scrollIntoView({ block: 'nearest' })
  }

  function opened() {
    setOpen(true)
    // The chosen region is where the list opens.
    const at = query === null && value ? matches.findIndex((match) => match.region === value) : 0
    setActive(Math.max(0, at))
    window.requestAnimationFrame(() => document.getElementById(`${id}-option-${Math.max(0, at)}`)?.scrollIntoView({ block: 'nearest' }))
  }

  return (
    <div className="field">
      <label htmlFor={id}>Регион</label>
      <div className="combo">
        <input
          id={id}
          className="input combo-input"
          role="combobox"
          aria-expanded={open}
          aria-controls={`${id}-list`}
          aria-autocomplete="list"
          aria-activedescendant={open && matches[active] ? `${id}-option-${active}` : undefined}
          placeholder="Выбери из списка или начни вводить"
          autoComplete="off"
          value={query ?? value ?? ''}
          onFocus={opened}
          onClick={() => !open && opened()}
          onChange={(event) => {
            setQuery(event.target.value)
            setOpen(true)
            setActive(0)
          }}
          onBlur={() => {
            setOpen(false)
            setQuery(null)
          }}
          onKeyDown={(event) => {
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
              event.preventDefault()
              if (!open) opened()
              else move(active + (event.key === 'ArrowDown' ? 1 : -1))
            } else if (event.key === 'Enter') {
              // Enter takes the highlighted region instead of sending the step half-answered.
              event.preventDefault()
              if (open && matches[active]) choose(matches[active].region)
            } else if (event.key === 'Escape') {
              setOpen(false)
              setQuery(null)
            }
          }}
        />
        <ChevronDown className="combo-chevron" size={20} aria-hidden />
        {open && (
          <ul id={`${id}-list`} role="listbox" aria-label="Регионы" className="combo-list">
            {matches.length === 0 ? (
              <li className="combo-empty">Такого региона не нашлось. Проверь написание или введи свой город</li>
            ) : (
              matches.map((match, index) => (
                <li
                  key={match.region}
                  id={`${id}-option-${index}`}
                  role="option"
                  aria-selected={match.region === value}
                  className={['combo-option', index === active && 'is-active', match.region === value && 'is-selected'].filter(Boolean).join(' ')}
                  // Before the field loses focus, or the list would close under the pointer.
                  onMouseDown={(event) => {
                    event.preventDefault()
                    choose(match.region)
                  }}
                  onMouseEnter={() => setActive(index)}
                >
                  <span>{match.region}</span>
                  {match.via && <small>{match.via}</small>}
                </li>
              ))
            )}
          </ul>
        )}
      </div>
    </div>
  )
}
