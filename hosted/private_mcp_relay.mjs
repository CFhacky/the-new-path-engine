import { createHash, randomUUID, timingSafeEqual } from 'node:crypto';
import { createServer } from 'node:http';
import { setTimeout as sleep } from 'node:timers/promises';
import { fixtureOAuth } from './fixture_mcp_oauth.mjs';

const maxBytes = 128_000;
// A recovery includes authenticated source readback and the actual pinned skill
// instructions. Keep the larger bound confined to that live client and job.
const maxRecoveryBytes = 1_048_576;
const maxPending = 8;
const tools = new Set(['preview_gm_rule', 'read_gm_npc', 'preview_gm_continuity']);
const recoveryTool = 'route_campaign_recovery';
const methods = new Set(['initialize', 'ping', 'notifications/initialized', 'tools/list', 'tools/call']);
const json = 'application/json';
const backend = 'http://127.0.0.1:8789/mcp';

function digest(value) {
  return createHash('sha256').update(value).digest('hex');
}

function authorized(request, digests) {
  const bearer = request.headers.authorization?.match(/^Bearer ([A-Za-z0-9_-]{32,128})$/i);
  if (!bearer) return false;
  const supplied = Buffer.from(digest(bearer[1]), 'hex');
  return digests.some(value => timingSafeEqual(Buffer.from(value, 'hex'), supplied));
}

function send(response, status, content, challenge = 'Bearer') {
  response.writeHead(status, {
    'Cache-Control': 'no-store',
    ...(status === 401 ? { 'WWW-Authenticate': challenge } : {}),
    ...(status === 405 ? { Allow: 'POST' } : {}),
    ...(content ? { 'Content-Type': json } : {}),
  });
  response.end(content ? JSON.stringify(content) : undefined);
}

async function read(request, limit = maxBytes) {
  const chunks = [];
  let size = 0;
  let oversized = false;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > limit) {
      oversized = true;
      chunks.length = 0;
    }
    if (!oversized) chunks.push(chunk);
  }
  if (oversized) {
    const error = new Error('body too large');
    error.status = 413;
    throw error;
  }
  return { body: JSON.parse(Buffer.concat(chunks).toString('utf8')), bytes: size };
}

function rpcError(response, status, request, message) {
  send(response, status, { jsonrpc: '2.0', id: request?.id ?? null,
    error: { code: -32000, message } });
}

function isRecovery(payload) {
  return payload.method === 'tools/call' && payload.params?.name === recoveryTool;
}

function filterDiscovery(job, body) {
  if (job.request.method !== 'tools/list' || !Array.isArray(body.result?.tools)) return body;
  const visible = tool => tools.has(tool?.name) || (job.live && tool?.name === recoveryTool);
  return { ...body, result: { ...body.result, tools: body.result.tools.filter(visible) } };
}

export function relay(clientDigests, workerDigest, oauth, liveClientDigest) {
  if (!clientDigests.length || clientDigests.includes(workerDigest)
      || [...clientDigests, workerDigest].some(value => !/^[0-9a-f]{64}$/.test(value ?? ''))) {
    throw new Error('Configure separate SHA-256 client and worker credentials.');
  }
  if (liveClientDigest && !clientDigests.includes(liveClientDigest)) {
    throw new Error('The live campaign client must be a configured bearer client.');
  }

  const jobs = new Map();
  let worker = null;
  function dispatch() {
    const waiting = [...jobs.values()].find(job => !job.claimed);
    if (!worker || !waiting) return;
    const response = worker.response;
    worker = null;
    waiting.claimed = true;
    send(response, 200, { id: waiting.id, request: waiting.request, version: waiting.version });
  }

  return createServer(async (request, response) => {
    try {
      const path = request.url;
      if (path === '/health' && request.method === 'GET') return send(response, 200, { ok: true });
      if (oauth && await oauth.route(request, response)) return;
      const completion = path.match(/^\/worker\/result\/([a-f0-9-]{36})$/);
      if (!['/mcp', '/worker/next'].includes(path) && !completion) return send(response, 404);
      const mcp = path === '/mcp';
      if (!authorized(request, mcp ? clientDigests : [workerDigest]) && !(mcp && oauth?.valid(request))) {
        return send(response, 401, undefined, mcp ? oauth?.challenge : undefined);
      }
      if (request.method !== 'POST') return send(response, 405);
      if (path === '/worker/next') {
        if (worker) return send(response, 409);
        const lease = { response };
        worker = lease;
        const timeout = setTimeout(() => {
          if (worker === lease) {
            worker = null;
            send(response, 204);
          }
        }, 12_000);
        response.once('close', () => {
          clearTimeout(timeout);
          if (worker === lease) worker = null;
        });
        return dispatch();
      }
      if (completion) {
        const job = jobs.get(completion[1]);
        if (!job?.claimed) return send(response, 404);
        let result;
        try {
          ({ body: result } = await read(request,
            job.live && isRecovery(job.request) ? maxRecoveryBytes : maxBytes));
        } catch (error) {
          rpcError(job.response, 502, job.request, 'Private GM backend returned an invalid or oversized response.');
          return send(response, error.status === 413 ? 413 : 400);
        }
        if (result.status === 202) {
          send(job.response, 202);
        } else if (result.status === 200 && result.body?.jsonrpc === '2.0') {
          if (job.request.method === 'tools/list' && !result.body.error && !Array.isArray(result.body.result?.tools)) {
            rpcError(job.response, 502, job.request, 'Private GM backend returned an invalid tool list.');
          } else {
            send(job.response, 200, filterDiscovery(job, result.body));
          }
        } else {
          rpcError(job.response, 502, job.request, 'Private GM backend is unavailable.');
        }
        return send(response, 204);
      }
      const live = Boolean(liveClientDigest && authorized(request, [liveClientDigest]));
      const { body: payload, bytes } = await read(request, live ? maxRecoveryBytes : maxBytes);
      if (payload?.jsonrpc !== '2.0' || !methods.has(payload.method)) {
        return rpcError(response, 400, payload, 'Unsupported MCP request.');
      }
      const recovery = isRecovery(payload);
      if (bytes > maxBytes && !recovery) {
        return rpcError(response, 413, payload, 'This MCP request exceeds the ordinary request size limit.');
      }
      if (payload.method === 'tools/call') {
        const scope = payload.params?.arguments?.scope;
        const inLiveScope = scope === 'universe-2-readonly' && live;
        const allowed = recovery ? inLiveScope
          : tools.has(payload.params?.name) && (scope === 'hosted-acceptance' || inLiveScope);
        if (!allowed) {
          return rpcError(response, 403, payload, 'This client is not authorized for the requested read-only scope.');
        }
      }
      if (jobs.size >= maxPending) return rpcError(response, 503, payload, 'Private GM relay is busy.');
      const id = randomUUID();
      const version = request.headers['mcp-protocol-version'];
      jobs.set(id, { id, response, request: payload, live,
        version: /^\d{4}-\d{2}-\d{2}$/.test(version) ? version : undefined });
      const timeout = setTimeout(() => rpcError(response, 504, payload, 'Private GM worker did not respond.'),
        recovery ? 28_000 : 20_000);
      response.once('close', () => {
        clearTimeout(timeout);
        jobs.delete(id);
      });
      return dispatch();
    } catch (error) {
      if (!response.headersSent) send(response, error.status === 413 ? 413 : 400);
    }
  });
}

async function work() {
  const target = new URL(process.env.GM_RELAY_URL);
  if (target.protocol !== 'https:' || target.username || target.password || target.search || target.hash) {
    throw new Error('Configure the verified HTTPS relay origin.');
  }
  const workerKey = process.env.GM_RELAY_WORKER_KEY;
  const backendKey = process.env.GM_HOSTED_CLAUDE_BEARER;
  if ([workerKey, backendKey].some(value => !/^[A-Za-z0-9_-]{32,128}$/.test(value ?? ''))) {
    throw new Error('Configure worker and local fixture credentials.');
  }
  const headers = { Authorization: `Bearer ${workerKey}`, 'Content-Type': json };
  for (;;) {
    try {
      const next = await fetch(new URL('/worker/next', target), {
        method: 'POST', headers, redirect: 'error', signal: AbortSignal.timeout(18_000),
      });
      if (next.status === 204) continue;
      if (next.status === 401) {
        process.stderr.write('The relay rejected the worker credential.\n');
        process.exitCode = 1;
        return;
      }
      if (!next.ok) throw new Error('worker poll failed');
      const job = await next.json();
      const upstreamHeaders = {
        Authorization: `Bearer ${backendKey}`, 'Content-Type': json,
        Accept: 'application/json, text/event-stream',
      };
      if (job.version) upstreamHeaders['MCP-Protocol-Version'] = job.version;
      let result = { status: 502 };
      try {
        const output = await fetch(backend, {
          method: 'POST', headers: upstreamHeaders, body: JSON.stringify(job.request),
          redirect: 'error', signal: AbortSignal.timeout(isRecovery(job.request) ? 22_000 : 6_000),
        });
        if (output.status === 202) result = { status: 202 };
        if (output.ok && output.headers.get('content-type')?.includes(json)) {
          result = { status: output.status, body: await output.json() };
        }
      } catch {
        // Report an unavailable fixture, keeping its payload and credentials out of logs.
      }
      await fetch(new URL(`/worker/result/${job.id}`, target), {
        method: 'POST', headers, body: JSON.stringify(result),
        redirect: 'error', signal: AbortSignal.timeout(5_000),
      });
    } catch {
      await sleep(2_000);
    }
  }
}

if (process.argv[2] === 'serve') {
  const oauth = process.env.GM_RELAY_OAUTH_ENTRY_DIGEST
    ? fixtureOAuth(`https://${process.env.RENDER_EXTERNAL_HOSTNAME}`, process.env.GM_RELAY_OAUTH_ENTRY_DIGEST)
    : undefined;
  relay(process.env.GM_RELAY_CLIENT_DIGESTS?.split(',') ?? [], process.env.GM_RELAY_WORKER_DIGEST, oauth,
    process.env.GM_RELAY_LIVE_CLIENT_DIGEST)
    .listen(Number(process.env.PORT || 10000), '0.0.0.0');
} else if (process.argv[2] === 'worker') {
  await work();
}
