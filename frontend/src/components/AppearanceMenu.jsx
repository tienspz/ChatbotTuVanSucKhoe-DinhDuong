import { useEffect, useRef, useState } from 'react';

const themeOptions = [
  { value: 'system', label: 'Theo thiết bị' },
  { value: 'light', label: 'Sáng' },
  { value: 'dark', label: 'Tối' },
];

const backgroundOptions = [
  { value: 'sage', label: 'Xanh lá tươi' },
  { value: 'warm', label: 'Kem ấm' },
  { value: 'sky', label: 'Xanh trời' },
];

export default function AppearanceMenu({
  theme,
  onThemeChange,
  background,
  onBackgroundChange,
}) {
  const [open, setOpen] = useState(false);
  const menuRef = useRef(null);
  const triggerRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;

    function handlePointerDown(event) {
      if (!menuRef.current?.contains(event.target)) setOpen(false);
    }

    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        setOpen(false);
        triggerRef.current?.focus();
      }
    }

    document.addEventListener('pointerdown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [open]);

  return <div className="appearance-menu" ref={menuRef}>
    <button
      ref={triggerRef}
      type="button"
      className="appearance-trigger"
      aria-expanded={open}
      aria-controls="appearance-options"
      onClick={() => setOpen(current => !current)}
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M12 3a9 9 0 1 0 0 18h1.2a2 2 0 0 0 1.5-3.3 1.3 1.3 0 0 1 1-2.2h1.1A4.2 4.2 0 0 0 21 11.3C21 6.7 16.9 3 12 3Z" />
        <circle cx="7.5" cy="10" r=".8" />
        <circle cx="10" cy="7" r=".8" />
        <circle cx="14" cy="7" r=".8" />
      </svg>
      <span>Giao diện</span>
    </button>
    {open && <div
      className="appearance-popover"
      id="appearance-options"
      role="group"
      aria-label="Tùy chỉnh giao diện"
    >
      <p className="appearance-title">Tùy chỉnh giao diện</p>
      <fieldset className="appearance-fieldset">
        <legend>Chế độ màu</legend>
        {themeOptions.map(option => <label className="appearance-option" key={option.value}>
          <input
            type="radio"
            name="chat-theme"
            value={option.value}
            checked={theme === option.value}
            onChange={() => onThemeChange(option.value)}
          />
          <span>{option.label}</span>
        </label>)}
      </fieldset>
      <fieldset className="appearance-fieldset">
        <legend>Màu nền</legend>
        {backgroundOptions.map(option => <label className="appearance-option" key={option.value}>
          <input
            type="radio"
            name="chat-background"
            value={option.value}
            checked={background === option.value}
            onChange={() => onBackgroundChange(option.value)}
          />
          <span className={`appearance-swatch swatch-${option.value}`} aria-hidden="true" />
          <span>{option.label}</span>
        </label>)}
      </fieldset>
    </div>}
  </div>;
}
