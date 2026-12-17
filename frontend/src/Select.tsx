import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Search } from 'lucide-react';
import './select.css';

export interface SelectOption {
  value: string;
  label: string;
}
export function Select({
  value,
  options,
  onChange,
  disabled,
  label,
  className = '',
}: {
  value: string;
  options: SelectOption[];
  onChange: (value: string) => void;
  disabled?: boolean;
  label: string;
  className?: string;
}) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const filtered = options.filter((o) =>
    o.label.toLocaleLowerCase('ru').includes(query.toLocaleLowerCase('ru')),
  );
  const close = () => {
    setOpen(false);
    setQuery('');
  };
  const choose = (next: string) => {
    onChange(next);
    close();
    trigger.current?.focus();
  };
  useLayoutEffect(() => {
    if (!open || !menu.current || !trigger.current) return;
    const popup = menu.current;
    const viewport = window.visualViewport;
    popup.showPopover();
    const place = () => {
      const rect = trigger.current!.getBoundingClientRect();
      const bottom = (viewport?.height ?? innerHeight) + (viewport?.offsetTop ?? 0);
      const above = bottom - rect.bottom < 210 && rect.top > bottom / 2;
      const height = Math.min(
        320,
        Math.max(100, above ? rect.top - 16 : bottom - rect.bottom - 16),
      );
      popup.style.width = `${Math.min(Math.max(rect.width, 220), innerWidth - 24)}px`;
      popup.style.maxHeight = `${height}px`;
      popup.style.left = `${Math.max(12, Math.min(rect.left, innerWidth - popup.offsetWidth - 12))}px`;
      popup.style.top = `${above ? rect.top - popup.offsetHeight - 6 : rect.bottom + 6}px`;
    };
    place();
    const dismiss = (event: Event) => {
      if (!popup.contains(event.target as Node) && !trigger.current?.contains(event.target as Node))
        close();
    };
    document.addEventListener('pointerdown', dismiss);
    document.addEventListener('focusin', dismiss);
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    viewport?.addEventListener('resize', place);
    return () => {
      if (popup.matches(':popover-open')) popup.hidePopover();
      document.removeEventListener('pointerdown', dismiss);
      document.removeEventListener('focusin', dismiss);
      window.removeEventListener('resize', place);
      window.removeEventListener('scroll', place, true);
      viewport?.removeEventListener('resize', place);
    };
  }, [open]);
  useEffect(() => {
    if (disabled) close();
  }, [disabled]);
  useEffect(() => {
    if (open)
      menu.current?.querySelector(`[data-index="${active}"]`)?.scrollIntoView({ block: 'nearest' });
  }, [active, open]);
  const keyboard = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape' && open) {
      event.preventDefault();
      event.stopPropagation();
      close();
      trigger.current?.focus();
    } else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        setActive(
          Math.max(
            0,
            options.findIndex((o) => o.value === value),
          ),
        );
      } else
        setActive((i) =>
          event.key === 'Home'
            ? 0
            : event.key === 'End'
              ? filtered.length - 1
              : Math.max(
                  0,
                  Math.min(filtered.length - 1, i + (event.key === 'ArrowDown' ? 1 : -1)),
                ),
        );
    } else if (event.key === 'Enter' && open) {
      event.preventDefault();
      if (filtered[active]) choose(filtered[active].value);
    } else if (event.key === 'Tab' && open) close();
  };
  return (
    <span className={`custom-select ${className}`} onKeyDown={keyboard}>
      <button
        ref={trigger}
        type="button"
        className="select-trigger"
        disabled={disabled}
        role="combobox"
        aria-label={label}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-activedescendant={open && filtered[active] ? `${id}-${active}` : undefined}
        onClick={() => {
          if (open) close();
          else {
            setActive(
              Math.max(
                0,
                options.findIndex((o) => o.value === value),
              ),
            );
            setOpen(true);
          }
        }}
      >
        <span>{options.find((o) => o.value === value)?.label || label}</span>
        <ChevronDown size={16} />
      </button>
      {open && (
        <div ref={menu} className="select-popover" popover="manual">
          {options.length > 8 && (
            <div className="select-search">
              <Search size={16} />
              <input
                type="search"
                value={query}
                aria-label={`Поиск: ${label}`}
                placeholder="Найти…"
                onChange={(e) => {
                  setQuery(e.target.value);
                  setActive(0);
                }}
              />
            </div>
          )}
          <div id={id} role="listbox" aria-label={label} className="select-options">
            {filtered.map((option, index) => (
              <button
                key={option.value}
                id={`${id}-${index}`}
                data-index={index}
                type="button"
                role="option"
                tabIndex={-1}
                aria-selected={value === option.value}
                className={`select-option ${active === index ? 'is-active' : ''}`}
                onPointerMove={() => setActive(index)}
                onClick={() => choose(option.value)}
              >
                <span>{option.label}</span>
                {value === option.value && <Check size={16} />}
              </button>
            ))}
            {!filtered.length && <span className="select-empty">Ничего не найдено</span>}
          </div>
        </div>
      )}
    </span>
  );
}
