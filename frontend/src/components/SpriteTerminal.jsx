import React, { useEffect, useRef } from 'react';
import { Terminal as XTerm } from '@xterm/xterm';
import { FitAddon } from '@xterm/addon-fit';

const MONO_STACK =
  "'JetBrains Mono', 'Fira Code', 'Fira Code Mono', 'Fira Mono', 'Cascadia Mono', 'SF Mono', Menlo, Consolas, ui-monospace, monospace";

const TERMINAL_THEMES = {
  dark: {
    background: '#11141a',
    foreground: '#dde2ea',
    cursor: '#9be564',
    green: '#6fdc8c',
    selectionBackground: '#384152',
  },
  light: {
    background: '#f8fafc',
    foreground: '#1e293b',
    cursor: '#0f7b6c',
    green: '#187a3b',
    selectionBackground: '#cbd5e1',
  },
};

export default function SpriteTerminal({
  session,
  onStatus,
  theme = 'dark',
  reconnectKey = 0,
  spriteName = '',
}) {
  const host = useRef(null);
  const termRef = useRef(null);

  useEffect(() => {
    if (termRef.current) {
      termRef.current.options.theme = TERMINAL_THEMES[theme] || TERMINAL_THEMES.dark;
    }
  }, [theme]);

  useEffect(() => {
    if (!host.current) return undefined;
    let disposed = false;
    const terminal = new XTerm({
      cursorBlink: true,
      convertEol: true,
      fontSize: 12.5,
      lineHeight: 1.35,
      fontFamily: MONO_STACK,
      theme: TERMINAL_THEMES[theme] || TERMINAL_THEMES.dark,
      scrollback: 3000,
    });
    termRef.current = terminal;
    const fit = new FitAddon();
    terminal.loadAddon(fit);
    terminal.open(host.current);
    const fitNow = () => {
      if (disposed) return;
      try {
        fit.fit();
      } catch {
        // Ignore fit before layout settles.
      }
    };
    fitNow();
    document.fonts?.ready?.then(fitNow);

    const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const query = new URLSearchParams({
      session_id: session,
      rows: String(terminal.rows),
      cols: String(terminal.cols),
    });
    const terminalId = localStorage.getItem(`rc-terminal-${session}`);
    if (terminalId) query.set('terminal_id', terminalId);

    onStatus('Connecting');
    const socket = new WebSocket(`${scheme}//${location.host}/api/terminal?${query}`);
    socket.binaryType = 'arraybuffer';
    socket.onopen = () => {
      onStatus('Connected');
      fitNow();
      terminal.focus();
    };
    socket.onclose = () => onStatus('Disconnected');
    socket.onerror = () => onStatus('Reconnecting');
    socket.onmessage = event => {
      if (typeof event.data !== 'string') {
        terminal.write(new Uint8Array(event.data));
        return;
      }
      try {
        const message = JSON.parse(event.data);
        if (message.type === 'session_info' && message.id) {
          localStorage.setItem(`rc-terminal-${session}`, message.id);
        } else if (message.type === 'terminal_error') {
          terminal.writeln(`\r\n[Sprite terminal error] ${message.message}`);
        } else if (message.type === 'terminal_exit') {
          localStorage.removeItem(`rc-terminal-${session}`);
          terminal.writeln(`\r\n[Sprite shell exited: ${message.code}]`);
        } else {
          terminal.write(event.data);
        }
      } catch {
        terminal.write(event.data);
      }
    };

    const dataDisposable = terminal.onData(data => {
      if (socket.readyState === WebSocket.OPEN) {
        socket.send(new TextEncoder().encode(data));
      }
    });
    const resizeDisposable = terminal.onResize(size => {
      if (socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: 'resize', rows: size.rows, cols: size.cols }));
      }
    });

    const observer = new ResizeObserver(fitNow);
    observer.observe(host.current);
    window.addEventListener('resize', fitNow);

    return () => {
      disposed = true;
      observer.disconnect();
      window.removeEventListener('resize', fitNow);
      dataDisposable.dispose();
      resizeDisposable.dispose();
      socket.close();
      terminal.dispose();
      termRef.current = null;
    };
  }, [session, reconnectKey, onStatus]);

  return (
    <div
      className="xterm-host"
      ref={host}
      aria-label={spriteName ? `Direct Sprite terminal for ${spriteName}` : 'Direct Sprite terminal'}
    />
  );
}
