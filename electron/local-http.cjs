'use strict';

const http = require('node:http');

function request(address, {method = 'GET', timeout = 2500} = {}) {
  return new Promise((resolve, reject) => {
    const outgoing = http.request(address, {method, signal: AbortSignal.timeout(timeout)}, resolve);
    outgoing.once('error', reject);
    outgoing.end();
  });
}

async function readJSON(address, options) {
  const response = await request(address, options);
  if (response.statusCode !== 200) {
    response.destroy();
    throw Error('O motor local não respondeu (HTTP ' + response.statusCode + ').');
  }
  const chunks = [];
  for await (const chunk of response) chunks.push(chunk);
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

module.exports = {request, readJSON};
