import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import * as Popover from '@radix-ui/react-popover'
import { Check, ChevronsUpDown, Search } from 'lucide-react'

export interface ComboboxProps {
  id?: string
  value: string
  onChange: (value: string) => void
  options: readonly string[]
  placeholder: string
  searchPlaceholder: string
  noResultsText: string
  disabled?: boolean
  invalid?: boolean
  /** Defaults to a plain case-insensitive substring match. */
  filterFn?: (option: string, query: string) => boolean
}

const defaultFilter = (option: string, query: string) =>
  option.toLowerCase().includes(query.trim().toLowerCase())

/**
 * Searchable single-select — a shadcn/ui-style combobox (Popover + type-to-filter
 * list) built directly on the already-vendored Radix Popover primitive. No
 * `cmdk` dependency: the option counts here (up to ~1448 cities total, ~124
 * per province) don't need virtualization, and the project prunes any
 * dependency it doesn't actually need.
 */
export default function Combobox({
  id,
  value,
  onChange,
  options,
  placeholder,
  searchPlaceholder,
  noResultsText,
  disabled,
  invalid,
  filterFn = defaultFilter,
}: ComboboxProps) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [highlighted, setHighlighted] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([])

  const filtered = useMemo(() => {
    if (!query.trim()) return options
    return options.filter((o) => filterFn(o, query))
  }, [options, query, filterFn])

  useEffect(() => {
    setHighlighted(0)
  }, [filtered])

  useEffect(() => {
    if (!open) setQuery('')
  }, [open])

  useEffect(() => {
    itemRefs.current[highlighted]?.scrollIntoView({ block: 'nearest' })
  }, [highlighted])

  function selectOption(option: string) {
    onChange(option)
    setOpen(false)
  }

  function handleKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setHighlighted((i) => Math.min(i + 1, filtered.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setHighlighted((i) => Math.max(i - 1, 0))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      const opt = filtered[highlighted]
      if (opt) selectOption(opt)
    }
  }

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          id={id}
          type="button"
          disabled={disabled}
          aria-invalid={invalid || undefined}
          className={`w-full flex items-center justify-between gap-2 border-2 rounded-xl px-4 py-3 text-sm text-start transition-colors bg-white disabled:opacity-60 disabled:cursor-not-allowed ${
            invalid
              ? 'border-red-300'
              : `border-gray-200 ${open ? 'border-primary' : ''}`
          }`}
        >
          <span className={`truncate ${value ? 'text-ink' : 'text-gray-400'}`}>
            {value || placeholder}
          </span>
          <ChevronsUpDown size={14} className="flex-shrink-0 text-gray-400" />
        </button>
      </Popover.Trigger>

      <Popover.Portal>
        <Popover.Content
          dir="rtl"
          align="start"
          sideOffset={6}
          collisionPadding={16}
          style={{
            width: 'var(--radix-popover-trigger-width)',
            maxHeight: 'var(--radix-popover-content-available-height)',
          }}
          className="z-50 flex flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-xl"
          onOpenAutoFocus={(e) => {
            e.preventDefault()
            inputRef.current?.focus()
          }}
        >
          <div className="flex items-center gap-2 border-b border-gray-100 px-3 py-2 flex-shrink-0">
            <Search size={14} className="flex-shrink-0 text-gray-400" />
            <input
              ref={inputRef}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={searchPlaceholder}
              className="w-full text-sm outline-none placeholder:text-gray-400"
            />
          </div>
          <div className="overflow-y-auto py-1" style={{ maxHeight: 280 }}>
            {filtered.length === 0 ? (
              <p className="px-4 py-6 text-center text-xs text-gray-400">
                {noResultsText}
              </p>
            ) : (
              filtered.map((option, i) => {
                const selected = option === value
                return (
                  <button
                    key={option}
                    ref={(el) => {
                      itemRefs.current[i] = el
                    }}
                    type="button"
                    onClick={() => selectOption(option)}
                    onMouseEnter={() => setHighlighted(i)}
                    className={`flex w-full items-center justify-between gap-2 px-4 py-2.5 text-start text-sm transition-colors ${
                      i === highlighted ? 'bg-amber-50' : ''
                    } ${selected ? 'font-semibold text-primary' : 'text-gray-700'}`}
                  >
                    <span className="truncate">{option}</span>
                    {selected && (
                      <Check size={14} className="flex-shrink-0" />
                    )}
                  </button>
                )
              })
            )}
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}
