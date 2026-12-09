import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { once } from 'node:events';
import test from 'node:test';

import { relay } from '../hosted/private_mcp_relay.mjs';

const credentials = {
  live: 'l'.repeat(40), fixture: 'f'.repeat(40), worker: 'w'.repeat(40), oauth: 'o'.repeat(40),
};
const digest = value => createHash('sha256').update(value).digest('hex');
const originalNames = ['preview_gm_rule', 'read_gm_npc', 'preview_gm_continuity'];
const recoveryName = 'route_campaign_recovery';
const inspectionName = 'route_campaign_inspection';

async function fixture(t) {
  const oauth = { route: () => false, valid: req => req.headers.authorization === `Bearer ${credentials.oauth}` };
  const server = relay([digest(credentials.live), digest(credentials.fixture)], digest(credentials.worker), oauth,
    digest(credentials.live));
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => {
    server.close();
    server.closeAllConnections();
  });
  const origin = `http://127.0.0.1:${server.address().port}`;
  function post(path, who, payload) {
    const headers = { 'Content-Type': 'application/json' };
    if (who) headers.Authorization = `Bearer ${credentials[who]}`;
    return fetch(`${origin}${path}`, { method: 'POST', headers, body: JSON.stringify(payload) });
  }
  return {
    request: (who, method, params) => post('/mcp', who, { jsonrpc: '2.0', id: 1, method, params }),
    async respond(result, expectedStatus = 204) {
      const queued = await post('/worker/next', 'worker', {});
      assert.equal(queued.status, 200);
      const job = await queued.json();
      const accepted = await post(`/worker/result/${job.id}`, 'worker', {
        status: 200, body: { jsonrpc: '2.0', id: job.request.id, result },
      });
      assert.equal(accepted.status, expectedStatus);
      return job.request;
    },
  };
}

test('tool discovery preserves the fixture tools and reserves private read routes for the live client', async t => {
  const server = await fixture(t);
  const advertised = [...originalNames, recoveryName, inspectionName, 'unexpected_tool'];
  for (const caller of ['fixture', 'oauth', 'live']) {
    const pending = server.request(caller, 'tools/list');
    const job = await server.respond({ tools: advertised.map(name => ({ name })) });
    const response = await pending;
    assert.equal(job.method, 'tools/list');
    assert.equal(response.status, 200);
    const packet = await response.json();
    assert.deepEqual(packet.result.tools.map(tool => tool.name),
      caller === 'live' ? [...originalNames, recoveryName, inspectionName] : originalNames);
  }
});

test('live recovery transports full source readback and skill text above the ordinary limit', async t => {
  const server = await fixture(t);
  const source = 'Authenticated source excerpt. '.repeat(6000);
  const content = 'Pinned skill instruction. '.repeat(8000);
  const pending = server.request('live', 'tools/call', {
    name: recoveryName,
    arguments: { scope: 'universe-2-readonly', request: 'Recover the held point.',
      source_readback: { pages: { source } } },
  });
  const result = { structuredContent: { status: 'prepared', skills: [{ files: [{ content }] }],
    writes: 0, rolls: 0, time_advanced: false, played: false } };
  const request = await server.respond(result);
  assert.equal(request.params.arguments.source_readback.pages.source, source);
  const response = await pending;
  assert.equal(response.status, 200);
  assert.deepEqual((await response.json()).result, result);
});

test('the larger body limit cannot be used by fixtures or ordinary live tools', async t => {
  const server = await fixture(t);
  const request = 'x'.repeat(140_000);
  for (const caller of ['fixture', 'oauth']) {
    const response = await server.request(caller, 'tools/call', {
      name: recoveryName, arguments: { scope: 'universe-2-readonly', request },
    });
    assert.equal(response.status, 413);
  }
  const ordinary = await server.request('live', 'tools/call', {
    name: 'read_gm_npc', arguments: { scope: 'universe-2-readonly', npc_id: request },
  });
  assert.equal(ordinary.status, 413);
  const tooLarge = await server.request('live', 'tools/call', {
    name: recoveryName,
    arguments: { scope: 'universe-2-readonly', request: 'Recover.', source_readback: 'x'.repeat(1_048_576) },
  });
  assert.equal(tooLarge.status, 413);
});

test('worker responses retain the ordinary limit outside a live recovery job', async t => {
  const server = await fixture(t);
  const pending = server.request('fixture', 'tools/call', {
    name: 'read_gm_npc', arguments: { scope: 'hosted-acceptance', npc_id: 'mara' },
  });
  await server.respond({ structuredContent: { unexpected: 'x'.repeat(140_000) } }, 413);
  const response = await pending;
  assert.equal(response.status, 502);
  assert.match((await response.json()).error.message, /oversized/);
});

test('only the authenticated live scope can call campaign recovery', async t => {
  const server = await fixture(t);
  const call = (caller, scope, name = recoveryName) => server.request(caller, 'tools/call', {
    name, arguments: { scope, request: 'Check the exact recovery beat.' },
  });
  assert.equal((await call(null, 'universe-2-readonly')).status, 401);
  for (const caller of ['fixture', 'oauth', 'live']) {
    assert.equal((await call(caller, 'hosted-acceptance')).status, 403);
  }
  for (const caller of ['fixture', 'oauth']) {
    assert.equal((await call(caller, 'universe-2-readonly')).status, 403);
  }
  assert.equal((await call('live', 'universe-2-readonly', 'unexpected_tool')).status, 403);

  const live = call('live', 'universe-2-readonly');
  const job = await server.respond({ structuredContent: { writes: 0, time_advanced: false } });
  assert.equal(job.params.name, recoveryName);
  assert.equal(job.params.arguments.scope, 'universe-2-readonly');
  assert.deepEqual((await (await live).json()).result.structuredContent, { writes: 0, time_advanced: false });

  const old = call('fixture', 'hosted-acceptance', 'read_gm_npc');
  assert.equal((await server.respond({ structuredContent: { writes: 0 } })).params.name, 'read_gm_npc');
  assert.equal((await old).status, 200);
});

test('campaign inspection reaches the worker only with live scope and credentials', async t => {
  const server = await fixture(t);
  const request = 'Check these proposed alternatives from the frozen checkpoint.';
  const invoke = (who, scope) => server.request(who, 'tools/call', {
    name: inspectionName, arguments: { scope, request },
  });
  assert.equal((await invoke(null, 'universe-2-readonly')).status, 401);
  for (const who of ['fixture', 'oauth']) assert.equal((await invoke(who, 'universe-2-readonly')).status, 403);
  assert.equal((await invoke('live', 'hosted-acceptance')).status, 403);
  const pending = invoke('live', 'universe-2-readonly');
  const result = { status: 'source_required', source_contract: 'x'.repeat(160_000), writes: 0 };
  const job = await server.respond({ structuredContent: result });
  assert.equal(job.params.name, inspectionName);
  assert.deepEqual((await (await pending).json()).result.structuredContent, result);
});
