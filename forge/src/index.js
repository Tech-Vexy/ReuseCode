/**
 * Rovo MCP actions: each export is a Forge function backing an `action`
 * module. Inputs arrive as the function's payload object.
 *
 * Forge caps action invocations at 55s while the reuse pipeline takes
 * minutes, so the full check is exposed as an async job pair:
 * `start-reuse-check` returns a job id immediately and
 * `reuse-check-status` polls it. The shorter tools stay synchronous.
 */
import { callMcpTool, summariseReport } from './mcp.js';

function requireIdea(payload) {
  const idea = payload && payload.idea;
  if (!idea || !String(idea).trim()) {
    throw new Error('idea is required');
  }
  return String(idea);
}

function requireFullName(payload) {
  const fullName = payload && payload.full_name;
  if (!fullName) {
    throw new Error('full_name is required');
  }
  return String(fullName);
}

export async function startReuseCheck(payload) {
  const idea = requireIdea(payload);
  return callMcpTool('start_reuse_check', { idea });
}

export async function reuseCheckStatus(payload) {
  const jobId = payload && payload.job_id;
  if (!jobId) {
    throw new Error('job_id is required');
  }
  const status = await callMcpTool('reuse_check_status', { job_id: String(jobId) });
  if (status.status === 'done' && status.result) {
    // Drop the raw report — it is large; the summary carries what agents need.
    const { result, ...rest } = status;
    return { ...rest, summary: summariseReport(result) };
  }
  return status;
}

export async function searchRepos(payload) {
  const idea = requireIdea(payload);
  const data = await callMcpTool('search_repos', { idea });
  const candidates = (data.discovery && data.discovery.candidates) || [];
  return {
    title: data.spec && data.spec.title,
    features: ((data.spec && data.spec.features) || []).map((f) => ({
      name: f.name,
      priority: f.priority,
    })),
    candidates: candidates.map((c) => ({
      full_name: c.full_name,
      url: c.url,
      description: c.description,
    })),
  };
}

export async function inspectRepo(payload) {
  const fullName = requireFullName(payload);
  const { idea = '', deep = false } = payload || {};
  return callMcpTool('inspect_repo', {
    full_name: fullName,
    idea: String(idea),
    deep: Boolean(deep),
  });
}

export async function scoreRepo(payload) {
  const fullName = requireFullName(payload);
  const { idea = '' } = payload || {};
  return callMcpTool('score_repo', {
    full_name: fullName,
    idea: String(idea),
  });
}

export async function repoInfo(payload) {
  const fullName = requireFullName(payload);
  return callMcpTool('repo_info', { full_name: fullName });
}
