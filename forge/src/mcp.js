/**
 * Shared client for the ReuseCode MCP endpoint.
 *
 * The endpoint is the Fly app's authenticated /mcp pass-through
 * (https://reusecode.fly.dev/mcp), which proxies to the MCP server running
 * inside the Fly.io Sprite. Forge functions present the MCP bearer token;
 * the Sprites URL token never leaves the Fly Machine.
 *
 * Configuration (set with `forge variables set --encrypt`):
 *   REUSECODE_MCP_TOKEN - bearer token for the /mcp endpoint (required)
 *   REUSECODE_MCP_URL   - optional override, defaults to the production app
 */

const MCP_URL =
  process.env.REUSECODE_MCP_URL || 'https://reusecode.fly.dev/mcp';
const MCP_TOKEN = process.env.REUSECODE_MCP_TOKEN || '';

let nextId = 1;

/** Call one ReuseCode MCP tool and return its parsed JSON payload. */
export async function callMcpTool(name, args = {}) {
  if (!MCP_TOKEN) {
    throw new Error('REUSECODE_MCP_TOKEN is not configured for this Forge app');
  }
  const response = await fetch(MCP_URL, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json, text/event-stream',
      Authorization: `Bearer ${MCP_TOKEN}`,
    },
    body: JSON.stringify({
      jsonrpc: '2.0',
      id: nextId++,
      method: 'tools/call',
      params: { name, arguments: args },
    }),
  });
  const raw = await response.text();
  if (!response.ok) {
    throw new Error(`ReuseCode MCP returned HTTP ${response.status}: ${raw.slice(0, 300)}`);
  }
  let data;
  try {
    data = JSON.parse(raw);
  } catch {
    throw new Error(`ReuseCode MCP returned non-JSON: ${raw.slice(0, 300)}`);
  }
  if (data.error) {
    throw new Error(data.error.message || JSON.stringify(data.error));
  }
  const result = data.result || {};
  const text = (result.content || [])
    .map((c) => (c && c.text) || '')
    .join('\n');
  if (result.isError) {
    throw new Error(text.slice(0, 500) || 'MCP tool reported an error');
  }
  // Tool payloads are JSON-encoded strings inside the MCP content block.
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** Compact a full RunReport into the fields a verdict comment needs. */
export function summariseReport(report) {
  const plan = report.plan || {};
  const evaluations = (report.evaluations || [])
    .slice()
    .sort((a, b) => (b.score || 0) - (a.score || 0))
    .slice(0, 5)
    .map((e) => ({
      repo: e.full_name,
      score: e.score,
      verdict: e.verdict,
      license: e.license_spdx || 'unknown',
    }));
  return {
    verdict: plan.recommended_verdict,
    recommended_repository: plan.recommended_repository,
    recommended_commit: plan.recommended_commit,
    summary: plan.summary,
    evaluations,
    plan_path: report.plan_path,
  };
}

/** Extract plain text from an Atlassian Document Format node (best effort). */
export function adfText(node) {
  if (!node) return '';
  if (typeof node === 'string') return node;
  if (Array.isArray(node)) return node.map(adfText).join(' ');
  if (node.type === 'text') return node.text || '';
  if (node.type === 'hardBreak') return '\n';
  return (node.content || []).map(adfText).join(' ');
}

/** Wrap plain text as a minimal ADF doc for Jira comments. */
export function adfDoc(text) {
  const paragraphs = String(text)
    .split(/\n{2,}/)
    .map((chunk) => chunk.trim())
    .filter(Boolean)
    .map((chunk) => ({
      type: 'paragraph',
      content: [{ type: 'text', text: chunk.slice(0, 30000) }],
    }));
  if (!paragraphs.length) {
    paragraphs.push({ type: 'paragraph', content: [{ type: 'text', text: ' ' }] });
  }
  return { type: 'doc', version: 1, content: paragraphs };
}
