'use strict';

const assert = require('node:assert/strict');
const http = require('node:http');
const {once} = require('node:events');
const test = require('node:test');
const {request, readJSON} = require('../local-http.cjs');

test('native local requests handle streamed XML and interrupted downloads', async () => {
  const server = http.createServer((req, res) => {
    if (req.url === '/status') {
      res.end(JSON.stringify({ativas: 2}));
    } else if (req.url === '/xml') {
      res.write('<xmeml>');
      setImmediate(() => res.end('</xmeml>'));
    } else {
      res.writeHead(200, {'Content-Length': 100});
      res.write('<xmeml>');
      setTimeout(() => res.destroy(), 30);
    }
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const url = 'http://127.0.0.1:' + server.address().port;

  async function consume(route) {
    const response = await request(url + route);
    const chunks = [];
    for await (const chunk of response) chunks.push(chunk);
    return Buffer.concat(chunks).toString('utf8');
  }

  try {
    assert.deepEqual(await readJSON(url + '/status'), {ativas: 2});
    assert.equal(await consume('/xml'), '<xmeml></xmeml>');
    await assert.rejects(consume('/broken'));
    assert.equal(await consume('/xml'), '<xmeml></xmeml>');
  } finally {
    await new Promise(resolve => server.close(resolve));
  }
});
