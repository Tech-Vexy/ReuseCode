import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Command, FileCode2, Search } from 'lucide-react';

export default function CommandPalette({ open, onClose, commands = [], files = [], onOpenFile }) {
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef(null);

  useEffect(() => {
    if (open) {
      setQuery('');
      setActiveIndex(0);
      requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [open]);

  const items = useMemo(() => {
    const q = query.trim().toLowerCase();
    const matchedCommands = commands
      .filter(c => !q || c.label.toLowerCase().includes(q) || (c.hint || '').toLowerCase().includes(q))
      .map(c => ({ type: 'command', ...c }));
    const matchedFiles = files
      .filter(f => f.type === 'file' && (!q || f.path.toLowerCase().includes(q)))
      .slice(0, 12)
      .map(f => ({
        type: 'file',
        id: `file:${f.path}`,
        label: f.path.split('/').at(-1),
        hint: f.path,
        run: () => onOpenFile?.(f.path),
      }));
    return [...matchedCommands, ...matchedFiles];
  }, [query, commands, files, onOpenFile]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  if (!open) return null;

  const handleKeyDown = event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      onClose();
    } else if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActiveIndex(i => (items.length ? (i + 1) % items.length : 0));
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActiveIndex(i => (items.length ? (i - 1 + items.length) % items.length : 0));
    } else if (event.key === 'Enter' && items[activeIndex]) {
      event.preventDefault();
      items[activeIndex].run?.();
      onClose();
    }
  };

  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <div className="palette-dialog" onMouseDown={e => e.stopPropagation()} role="dialog" aria-label="Command palette">
        <div className="palette-input-row">
          <Search size={15} />
          <input
            ref={inputRef}
            className="palette-input"
            value={query}
            onChange={e => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Type a command or file name…"
          />
          <kbd className="kbd">ESC</kbd>
        </div>
        <div className="palette-list">
          {items.length === 0 ? (
            <div className="palette-empty">No matching commands or files</div>
          ) : (
            items.map((item, idx) => (
              <button
                key={item.id}
                type="button"
                className={`palette-item ${idx === activeIndex ? 'active' : ''}`}
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => {
                  item.run?.();
                  onClose();
                }}
              >
                <span className="palette-item-icon">
                  {item.type === 'file' ? <FileCode2 size={14} /> : <Command size={14} />}
                </span>
                <span className="palette-item-label">{item.label}</span>
                {item.hint && <span className="palette-item-hint">{item.hint}</span>}
                {item.shortcut && <kbd className="kbd">{item.shortcut}</kbd>}
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
