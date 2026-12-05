import React from 'react';

const EXT_LANG = {
  js: 'javascript', mjs: 'javascript', cjs: 'javascript', jsx: 'javascript',
  ts: 'typescript', tsx: 'typescript',
  py: 'python', pyi: 'python',
  rb: 'ruby',
  sh: 'shell', bash: 'shell', zsh: 'shell',
  yml: 'yaml', yaml: 'yaml',
  toml: 'yaml',
  html: 'html', htm: 'html', xml: 'html', svg: 'html',
  css: 'css', scss: 'css', less: 'css',
  json: 'json', jsonc: 'json',
  md: 'markdown', markdown: 'markdown',
  txt: 'text',
};

export const LANG_LABEL = {
  javascript: 'JavaScript',
  typescript: 'TypeScript',
  python: 'Python',
  ruby: 'Ruby',
  shell: 'Shell',
  yaml: 'YAML / TOML',
  html: 'HTML',
  css: 'CSS',
  json: 'JSON',
  markdown: 'Markdown',
  text: 'Plain text',
};

export function langFor(path = '') {
  const ext = (path.split('.').at(-1) || '').toLowerCase();
  return EXT_LANG[ext] || 'text';
}

const KEYWORDS = {
  javascript: 'const|let|var|function|return|if|else|for|while|do|switch|case|break|continue|new|try|catch|finally|throw|class|extends|super|this|import|export|from|default|async|await|yield|static|get|set|of|in|instanceof|typeof|delete|void|null|undefined|true|false|debugger|with',
  typescript: 'const|let|var|function|return|if|else|for|while|do|switch|case|break|continue|new|try|catch|finally|throw|class|extends|super|this|import|export|from|default|async|await|yield|static|get|set|of|in|instanceof|typeof|delete|void|null|undefined|true|false|interface|type|enum|implements|namespace|declare|readonly|public|private|protected|abstract|as|keyof|never|unknown|any|string|number|boolean|satisfies',
  python: 'def|return|if|elif|else|for|while|in|not|and|or|is|None|True|False|class|import|from|as|with|try|except|finally|raise|lambda|pass|break|continue|global|nonlocal|assert|yield|async|await|del|print|self|match|case',
  ruby: 'def|end|return|if|elsif|else|unless|for|while|until|in|do|begin|rescue|ensure|raise|class|module|include|extend|require|require_relative|attr_accessor|attr_reader|attr_writer|new|self|nil|true|false|and|or|not|then|yield|super|case|when|lambda|proc|puts|print|get|set|attr',
  shell: 'if|then|else|elif|fi|for|while|do|done|case|esac|in|function|return|local|export|source|alias|cd|echo|read|exit|set|shift|trap|getopts|select|until|break|continue|eval|exec|true|false|test|declare|typeset|readonly|unset|umask|wait|jobs|fg|bg|kill|nohup|nice|time|which|whereis|type|hash|help|history|command|builtin',
  yaml: 'true|false|null|yes|no|on|off',
  json: 'true|false|null',
  css: 'important|inherit|initial|unset|revert|auto|none|block|inline|flex|grid|absolute|relative|fixed|sticky|hidden|visible|solid|dashed|dotted|center|left|right|top|bottom|px|em|rem|vh|vw|%',
};

const NUM_RE = '\\b(?:0[xX][0-9a-fA-F_]+|\\d[\\d_]*(?:\\.[\\d_]+)?(?:[eE][+-]?\\d+)?)\\b';
const STR_RE = '"(?:[^"\\\\\\n]|\\\\.)*"|\'(?:[^\'\\\\\\n]|\\\\.)*\'|`(?:[^`\\\\]|\\\\.)*`';

export function highlightCode(code, lang) {
  if (!code || code.length > 300_000) return null;
  let re;
  let classes;
  if (lang === 'html') {
    re = /(<!--[\s\S]*?-->)|(<\/?[a-zA-Z][\w.-]*)|(\/?>)|("(?:[^"\\\n]|\\.)*")/g;
    classes = ['tok-comment', 'tok-keyword', 'tok-keyword', 'tok-string'];
  } else if (lang === 'css') {
    const kw = KEYWORDS.css;
    re = new RegExp(
      `(\\/\\*[\\s\\S]*?\\*\\/)|(${STR_RE})|(${NUM_RE}(?:px|em|rem|vh|vw|%|s|ms)?)|(#[0-9a-fA-F]{3,8}\\b)|(\\b(?:${kw})\\b)|(@[a-zA-Z-]+)|(\\.[a-zA-Z_-][\\w-]*)`,
      'g'
    );
    classes = ['tok-comment', 'tok-string', 'tok-number', 'tok-number', 'tok-keyword', 'tok-property', 'tok-property'];
  } else {
    const isHash = ['python', 'ruby', 'shell', 'yaml', 'text', 'markdown'].includes(lang);
    const kw = KEYWORDS[lang];
    const src = [isHash ? '#[^\\n]*' : '(?:\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?\\*\\/)', `(${STR_RE})`, `(${NUM_RE})`];
    const cls = ['tok-comment', 'tok-string', 'tok-number'];
    if (kw) {
      src.push(`\\b(?:${kw})\\b`);
      cls.push('tok-keyword');
    }
    if (['javascript', 'typescript', 'python'].includes(lang)) {
      src.push('\\b[A-Za-z_$][\\w$]*(?=\\s*\\()');
      cls.push('tok-function');
    }
    re = new RegExp(src.map(p => `(${p})`).join('|'), 'g');
    classes = cls;
  }

  const nodes = [];
  let last = 0;
  let match;
  while ((match = re.exec(code)) !== null) {
    if (match.index > last) nodes.push(code.slice(last, match.index));
    const token = match[0];
    let cls = 'tok-plain';
    for (let i = 1; i <= classes.length; i += 1) {
      if (match[i] !== undefined) {
        cls = classes[i - 1];
        break;
      }
    }
    nodes.push(React.createElement('span', { key: nodes.length, className: cls }, token));
    last = re.lastIndex;
    if (token === '') re.lastIndex += 1;
  }
  if (last < code.length) nodes.push(code.slice(last));
  return nodes;
}

export function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function mdInline(text) {
  const codes = [];
  let out = escapeHtml(text).replace(/`([^`\n]+)`/g, (_, code) => {
    codes.push(`<code class="md-inline">${code}</code>`);
    return `\u0001${codes.length - 1}\u0001`;
  });
  out = out
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[\s(])\*([^*\n]+)\*/g, '$1<em>$2</em>')
    .replace(/~~([^~]+)~~/g, '<del>$1</del>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  return out.replace(/\u0001(\d+)\u0001/g, (_, i) => codes[Number(i)]).replace(/\n/g, '<br>');
}

function isTableSep(line) {
  return /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(line) && line.includes('-');
}

function splitTableRow(line) {
  return line.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
}

export function renderMarkdown(src) {
  const lines = String(src || '').replace(/\r\n/g, '\n').split('\n');
  const out = [];
  let para = [];
  let i = 0;
  const flush = () => {
    if (para.length) {
      out.push(`<p>${mdInline(para.join('\n'))}</p>`);
      para = [];
    }
  };

  while (i < lines.length) {
    const line = lines[i];
    const fence = line.match(/^\s*```([\w.+-]*)/);
    if (fence) {
      flush();
      const lang = fence[1] || 'text';
      const code = [];
      i += 1;
      while (i < lines.length && !/^\s*```/.test(lines[i])) {
        code.push(lines[i]);
        i += 1;
      }
      i += 1;
      const raw = code.join('\n');
      out.push(
        `<div class="md-codewrap">` +
          `<div class="md-codehead"><span>${escapeHtml(lang)}</span><button type="button" class="md-copy-btn">Copy</button></div>` +
          `<pre class="md-code"><code>${escapeHtml(raw)}</code></pre>` +
        `</div>`
      );
      continue;
    }

    if (/^\s*$/.test(line)) {
      flush();
      i += 1;
      continue;
    }

    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      flush();
      const heads = splitTableRow(line);
      i += 2;
      const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) {
        rows.push(splitTableRow(lines[i]));
        i += 1;
      }
      out.push(
        `<div class="md-table-wrap"><table class="md-table"><thead><tr>${heads
          .map(h => `<th>${mdInline(h)}</th>`)
          .join('')}</tr></thead><tbody>${rows
          .map(r => `<tr>${r.map(c => `<td>${mdInline(c)}</td>`).join('')}</tr>`)
          .join('')}</tbody></table></div>`
      );
      continue;
    }

    const heading = line.match(/^(#{1,4})\s+(.*)/);
    if (heading) {
      flush();
      out.push(`<div class="md-h md-h${heading[1].length}">${mdInline(heading[2])}</div>`);
      i += 1;
      continue;
    }

    const bullet = /^\s*[-*+]\s+/.test(line);
    const numbered = /^\s*\d+[.)]\s+/.test(line);
    if (bullet || numbered) {
      flush();
      const tag = numbered ? 'ol' : 'ul';
      const itemRe = numbered ? /^\s*\d+[.)]\s+/ : /^\s*[-*+]\s+/;
      const items = [];
      while (i < lines.length && itemRe.test(lines[i])) {
        items.push(`<li>${mdInline(lines[i].replace(itemRe, ''))}</li>`);
        i += 1;
      }
      out.push(`<${tag}>${items.join('')}</${tag}>`);
      continue;
    }

    if (/^\s*>\s?/.test(line)) {
      flush();
      const quote = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        quote.push(lines[i].replace(/^\s*>\s?/, ''));
        i += 1;
      }
      out.push(`<blockquote>${mdInline(quote.join('\n'))}</blockquote>`);
      continue;
    }

    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) {
      flush();
      out.push('<hr>');
      i += 1;
      continue;
    }

    para.push(line);
    i += 1;
  }

  flush();
  return out.join('\n');
}
