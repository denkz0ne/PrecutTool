const crypto = require('node:crypto');
const http = require('node:http');

function isLoopback(address) {
  return address === '127.0.0.1' || address === '::1' || address === '::ffff:127.0.0.1';
}

function sendJson(response, status, value) {
  const body = Buffer.from(JSON.stringify(value));
  response.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': body.length,
    'cache-control': 'no-store',
  });
  response.end(body);
}

function safeTokenMatch(header, token) {
  const expected = Buffer.from('Bearer ' + token);
  const supplied = Buffer.from(typeof header === 'string' ? header : '');
  return supplied.length === expected.length && crypto.timingSafeEqual(supplied, expected);
}

function createAgentHostBridge(actions, token = crypto.randomBytes(32).toString('hex')) {
  const actionTable = Object.freeze({ ...actions });
  const server = http.createServer(async (request, response) => {
    if (!isLoopback(request.socket.remoteAddress)) {
      sendJson(response, 403, { detail: 'Loopback requests only.' });
      return;
    }
    if (request.method !== 'POST' || request.url !== '/agent-host') {
      sendJson(response, 404, { detail: 'Not found.' });
      return;
    }
    if (!safeTokenMatch(request.headers.authorization, token)) {
      sendJson(response, 401, { detail: 'Unauthorized.' });
      return;
    }
    if (!String(request.headers['content-type'] || '').toLowerCase().startsWith('application/json')) {
      sendJson(response, 415, { detail: 'JSON requests only.' });
      return;
    }

    let size = 0;
    const chunks = [];
    request.on('data', chunk => {
      size += chunk.length;
      if (size > 65536) {
        request.destroy();
        return;
      }
      chunks.push(chunk);
    });
    request.on('end', async () => {
      if (size > 65536) return;
      let body;
      try {
        body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
      } catch {
        sendJson(response, 400, { detail: 'Invalid JSON body.' });
        return;
      }
      if (!body || typeof body !== 'object' || Array.isArray(body) ||
          typeof body.action !== 'string' || !/^[a-z][a-z0-9_]{0,60}$/.test(body.action) ||
          !body.arguments || typeof body.arguments !== 'object' || Array.isArray(body.arguments) ||
          !Object.prototype.hasOwnProperty.call(actionTable, body.action)) {
        sendJson(response, 400, { detail: 'Unknown action or invalid arguments.' });
        return;
      }
      try {
        sendJson(response, 200, await actionTable[body.action](body.arguments));
      } catch (error) {
        sendJson(response, Number.isInteger(error.statusCode) ? error.statusCode : 500, {
          detail: error.message || 'Desktop host operation failed.',
        });
      }
    });
  });
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      server.removeListener('error', reject);
      resolve({
        url: 'http://127.0.0.1:' + server.address().port + '/agent-host',
        token,
        close: () => new Promise((done, fail) => server.close(error => error ? fail(error) : done())),
      });
    });
  });
}

module.exports = { createAgentHostBridge };
