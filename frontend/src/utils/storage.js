export function makeSessionId() {
  return globalThis.crypto?.randomUUID?.() || `s-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

export function shortLabel(value = '', max = 34) {
  return value.length > max ? `${value.slice(0, max)}…` : value;
}

export function baseName(value = '') {
  return value.split('/').at(-1) || value;
}

export function readJsonStorage(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

export function writeJsonStorage(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore storage quota or private-mode failures.
  }
}

export function readTextStorage(key, fallback = '') {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

export function writeTextStorage(key, value) {
  try {
    if (value == null) localStorage.removeItem(key);
    else localStorage.setItem(key, String(value));
  } catch {
    // Ignore storage failures.
  }
}

export function loadEditorState(target) {
  const parsed = readJsonStorage(`rc-editor-${target}`, null);
  if (parsed && Array.isArray(parsed.open) && parsed.files && typeof parsed.files === 'object') {
    return parsed;
  }
  return { open: [], files: {} };
}

export function formatRelativeTime(isoOrMs) {
  const ts = typeof isoOrMs === 'number' ? isoOrMs : Date.parse(isoOrMs || '');
  if (!ts || Number.isNaN(ts)) return '';
  const diff = Date.now() - ts;
  if (diff < 60_000) return 'just now';
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)}m ago`;
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)}h ago`;
  return new Date(ts).toLocaleDateString();
}

/**
 * Sort workspace entries hierarchically with directories grouped before files
 * at every nesting depth, matching standard IDE explorer ordering.
 */
export function sortWorkspaceEntries(entries) {
  const dirSet = new Set(
    entries.filter(e => e.type === 'directory').map(e => e.path)
  );
  return [...entries].sort((a, b) => {
    const aParts = a.path.split('/');
    const bParts = b.path.split('/');
    const shared = Math.min(aParts.length, bParts.length);
    for (let i = 0; i < shared; i += 1) {
      if (aParts[i] === bParts[i]) continue;
      const aPrefix = aParts.slice(0, i + 1).join('/');
      const bPrefix = bParts.slice(0, i + 1).join('/');
      const aIsDir = i < aParts.length - 1 || dirSet.has(aPrefix) || (aPrefix === a.path && a.type === 'directory');
      const bIsDir = i < bParts.length - 1 || dirSet.has(bPrefix) || (bPrefix === b.path && b.type === 'directory');
      if (aIsDir !== bIsDir) return aIsDir ? -1 : 1;
      return aParts[i].localeCompare(bParts[i], undefined, { sensitivity: 'base' });
    }
    return aParts.length - bParts.length;
  });
}
