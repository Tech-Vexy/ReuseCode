import React, { useMemo, useRef } from 'react';
import { highlightCode, langFor } from '../utils/markdown.js';

export default function CodeEditor({ value, path, onChange, onCursor, fontSize = 13 }) {
  const lang = langFor(path);
  const highlighted = useMemo(() => highlightCode(value, lang), [value, lang]);
  const preRef = useRef(null);
  const gutterRef = useRef(null);
  const textareaRef = useRef(null);

  const lineHeight = Math.round(fontSize * 1.6);

  const lines = useMemo(() => {
    const count = value ? value.split('\n').length : 1;
    return Array.from({ length: count }, (_, index) => index + 1);
  }, [value]);

  const syncScroll = event => {
    const ta = event.currentTarget;
    if (preRef.current) {
      preRef.current.scrollTop = ta.scrollTop;
      preRef.current.scrollLeft = ta.scrollLeft;
    }
    if (gutterRef.current) {
      gutterRef.current.style.transform = `translateY(${-ta.scrollTop}px)`;
    }
  };

  const reportCursor = event => {
    const ta = event.currentTarget;
    const pos = ta.selectionStart ?? 0;
    const before = value.slice(0, pos);
    const line = before.split('\n').length;
    const col = pos - before.lastIndexOf('\n');
    onCursor?.({ line, col });
  };

  const handleKeyDown = event => {
    if (event.key !== 'Tab') return;
    event.preventDefault();
    const ta = event.currentTarget;
    const start = ta.selectionStart ?? 0;
    const end = ta.selectionEnd ?? 0;

    if (event.shiftKey) {
      const lineStart = value.lastIndexOf('\n', start - 1) + 1;
      const selected = value.slice(lineStart, end);
      const linesBlock = selected.split('\n');
      let removedBeforeStart = 0;
      let totalRemoved = 0;
      const updated = linesBlock.map((line, idx) => {
        const match = line.match(/^( {1,2}|\t)/);
        if (!match) return line;
        const count = match[0].length;
        if (idx === 0) removedBeforeStart = Math.min(count, Math.max(0, start - lineStart));
        totalRemoved += count;
        return line.slice(count);
      });
      if (totalRemoved === 0) return;
      const nextValue = value.slice(0, lineStart) + updated.join('\n') + value.slice(end);
      onChange(nextValue);
      requestAnimationFrame(() => {
        if (!textareaRef.current) return;
        const nextStart = Math.max(lineStart, start - removedBeforeStart);
        const nextEnd = Math.max(nextStart, end - totalRemoved);
        textareaRef.current.setSelectionRange(nextStart, nextEnd);
      });
      return;
    }

    const nextValue = `${value.slice(0, start)}  ${value.slice(end)}`;
    onChange(nextValue);
    requestAnimationFrame(() => {
      if (!textareaRef.current) return;
      textareaRef.current.setSelectionRange(start + 2, start + 2);
    });
  };

  const styleVars = {
    '--editor-font-size': `${fontSize}px`,
    '--editor-line-height': `${lineHeight}px`,
  };

  return (
    <div className="code-editor-wrap" style={styleVars}>
      <div className="code-gutter" aria-hidden="true">
        <div className="code-gutter-inner" ref={gutterRef}>
          {lines.map(n => (
            <div key={n}>{n}</div>
          ))}
        </div>
      </div>
      <div className="code-editor-surface">
        <pre className="code-highlight" ref={preRef} aria-hidden="true">
          <code>{highlighted ?? value}</code>
        </pre>
        <textarea
          ref={textareaRef}
          className="code-editor"
          wrap="off"
          spellCheck="false"
          autoCapitalize="off"
          autoComplete="off"
          autoCorrect="off"
          value={value}
          onChange={event => onChange(event.target.value)}
          onKeyDown={handleKeyDown}
          onScroll={syncScroll}
          onSelect={reportCursor}
          onKeyUp={reportCursor}
          onClick={reportCursor}
        />
      </div>
    </div>
  );
}
