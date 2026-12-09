import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';

const client = 'new-path-gm-fixture';
const scope = 'fixture:read';
const ttl = 3600;
const refreshTtl = 30 * 24 * 3600;
const nonce = () => randomBytes(32).toString('base64url');
const sha = (text, format = 'hex') => createHash('sha256').update(text).digest(format);
const stableCallback = 'https://chatgpt.com/connector_platform_oauth_redirect';

function callbackAllowed(uri) {
  return uri === stableCallback || /^https:\/\/chatgpt\.com\/connector\/oauth\/[A-Za-z0-9_-]{8,100}$/.test(uri ?? '');
}

function clientAllowed(id, uri) {
  if (!callbackAllowed(uri)) return false;
  if (id === client || id === 'https://chatgpt.com/oauth/client.json') return true;
  const metadata = /^https:\/\/chatgpt\.com\/oauth\/([A-Za-z0-9_-]{8,100})\/client\.json$/.exec(id ?? '');
  return !!metadata && uri === `https://chatgpt.com/connector/oauth/${metadata[1]}`;
}

function reply(response, status, data) {
  response.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
  response.end(JSON.stringify(data));
}

function html(response, status, body) {
  response.writeHead(status, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store',
    'Content-Security-Policy': "default-src 'none'; form-action 'self' https://chatgpt.com; frame-ancestors 'none'; style-src 'unsafe-inline'",
    'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff' });
  response.end(`<!doctype html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>New Path private fixture</title><style>body{font:16px system-ui;color:#231f20;background:#f6f3ed;margin:10vh auto;padding:1.5rem;max-width:32rem}input,button{box-sizing:border-box;font:inherit;padding:.6rem;margin-top:.5rem}input{width:100%}button{background:#242324;color:white;border:0}</style></head><body>${body}</body></html>`);
}

async function parameters(request) {
  const chunks = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > 4096) throw new Error('Oversized form');
    chunks.push(chunk);
  }
  return new URLSearchParams(Buffer.concat(chunks).toString('utf8'));
}

function expire(records) {
  const now = Date.now();
  for (const [key, value] of records) {
    if (value.until <= now) records.delete(key);
  }
}

export function fixtureOAuth(origin, entryDigest) {
  if (!/^https:\/\/[a-z0-9.-]+$/.test(origin) || !/^[0-9a-f]{64}$/.test(entryDigest)) {
    throw new Error('Missing fixture OAuth origin or entry credential digest.');
  }
  const resource = `${origin}/mcp`;
  const resourceMetadata = `${origin}/.well-known/oauth-protected-resource/mcp`;
  const validResource = value => value === resource || value === origin || value === null;
  const transactions = new Map();
  const codes = new Map();
  const digestBytes = Buffer.from(entryDigest, 'hex');
  const sign = payload => createHmac('sha256', digestBytes).update(`${resource}\n${payload}`).digest('base64url');

  function issue(kind, clientId, lifetime) {
    const payload = Buffer.from(JSON.stringify({ kind, clientId, nonce: nonce(), until: Date.now() + lifetime * 1000 })).toString('base64url');
    return `${payload}.${sign(payload)}`;
  }

  function verify(value, kind) {
    const match = /^([A-Za-z0-9_-]{1,1024})\.([A-Za-z0-9_-]{43})$/.exec(value ?? '');
    if (!match || !timingSafeEqual(Buffer.from(match[2]), Buffer.from(sign(match[1])))) return null;
    const data = JSON.parse(Buffer.from(match[1], 'base64url').toString('utf8'));
    return data.kind === kind && data.until > Date.now() ? data : null;
  }

  function issueTokens(response, clientId, refreshToken) {
    reply(response, 200, { access_token: issue('access', clientId, ttl), token_type: 'Bearer', expires_in: ttl,
      refresh_token: refreshToken ?? issue('refresh', clientId, refreshTtl), scope });
  }

  return {
    challenge: `Bearer resource_metadata="${resourceMetadata}", scope="${scope}"`,
    valid(request) {
      const bearer = /^Bearer (\S+)$/i.exec(request.headers.authorization ?? '');
      return !!bearer && !!verify(bearer[1], 'access');
    },
    async route(request, response) {
      const path = new URL(request.url, origin);
      const get = request.method === 'GET';
      const post = request.method === 'POST';
      if (get && ['/.well-known/oauth-protected-resource', '/.well-known/oauth-protected-resource/mcp'].includes(path.pathname)) {
        reply(response, 200, { resource, authorization_servers: [origin], scopes_supported: [scope],
          bearer_methods_supported: ['header'] });
      } else if (get && ['/.well-known/oauth-authorization-server', '/.well-known/openid-configuration'].includes(path.pathname)) {
        reply(response, 200, { issuer: origin, authorization_endpoint: `${origin}/authorize`,
          token_endpoint: `${origin}/token`, scopes_supported: [scope], response_types_supported: ['code'],
          grant_types_supported: ['authorization_code', 'refresh_token'], code_challenge_methods_supported: ['S256'],
          token_endpoint_auth_methods_supported: ['none'], client_id_metadata_document_supported: true });
      } else if (get && path.pathname === '/authorize') {
        const p = path.searchParams;
        const redirect = p.get('redirect_uri');
        const clientId = p.get('client_id');
        const state = p.get('state') ?? '';
        const challenge = p.get('code_challenge') ?? '';
        const requested = p.get('scope');
        expire(transactions);
        if (!clientAllowed(clientId, redirect) || p.get('response_type') !== 'code'
            || p.get('code_challenge_method') !== 'S256' || !/^[A-Za-z0-9_-]{43}$/.test(challenge)
            || !state || state.length > 512 || !validResource(p.get('resource'))
            || (requested && requested !== scope)) {
          reply(response, 400, { error: 'invalid_request' });
        } else if (transactions.size >= 16) {
          reply(response, 429, { error: 'try_again_later' });
        } else {
          const transaction = nonce();
          transactions.set(transaction, { redirect, clientId, state, challenge, until: Date.now() + 300_000 });
          html(response, 200, `<h1>Connect New Path Private GM</h1><p>Allow ChatGPT to run three read-only checks against the isolated campaign fixture.</p><form method="post" action="/authorize"><input type="hidden" name="transaction" value="${transaction}"><label>Fixture connection code<input name="entry" type="password" required autocomplete="off"></label><button type="submit">Connect fixture</button></form>`);
        }
      } else if (post && path.pathname === '/authorize') {
        const p = await parameters(request);
        expire(transactions);
        expire(codes);
        const transaction = p.get('transaction');
        const grant = transactions.get(transaction);
        transactions.delete(transaction);
        const entry = p.get('entry') ?? '';
        if (!grant || !timingSafeEqual(digestBytes, Buffer.from(sha(entry), 'hex'))) {
          html(response, 403, '<h1>Connection code rejected</h1><p>Start a fresh connector sign-in.</p>');
        } else if (codes.size >= 16) {
          reply(response, 429, { error: 'try_again_later' });
        } else {
          const code = nonce();
          codes.set(sha(code), { ...grant, until: Date.now() + 90_000 });
          const redirect = new URL(grant.redirect);
          redirect.searchParams.set('code', code);
          redirect.searchParams.set('state', grant.state);
          response.writeHead(303, { Location: redirect.href, 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer' });
          response.end();
        }
      } else if (post && path.pathname === '/token') {
        const p = await parameters(request);
        if (p.get('grant_type') === 'refresh_token') {
          const token = p.get('refresh_token');
          const refresh = verify(token, 'refresh');
          if (!refresh || p.get('client_id') !== refresh.clientId || !validResource(p.get('resource'))
              || (p.has('scope') && p.get('scope') !== scope)) {
            reply(response, 400, { error: 'invalid_grant' });
          } else {
            issueTokens(response, refresh.clientId, token);
          }
          return true;
        }
        expire(codes);
        const key = sha(p.get('code') ?? '');
        const grant = codes.get(key);
        const verifier = p.get('code_verifier') ?? '';
        if (!grant || p.get('grant_type') !== 'authorization_code'
            || grant.clientId !== p.get('client_id') || grant.redirect !== p.get('redirect_uri')
            || !/^[A-Za-z0-9._~-]{43,128}$/.test(verifier) || sha(verifier, 'base64url') !== grant.challenge
            || !validResource(p.get('resource'))) {
          reply(response, 400, { error: 'invalid_grant' });
        } else {
          codes.delete(key);
          issueTokens(response, grant.clientId);
        }
      } else {
        return false;
      }
      return true;
    },
  };
}
