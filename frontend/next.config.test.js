const assert = require('node:assert/strict');
const test = require('node:test');
const nextConfig = require('./next.config.js');

test('permanently redirects direct Vercel visits to the public calculator', async () => {
  const publicUrl = 'https://www.policyengine.org/us/rhode-island-ctc-calculator';
  const has = [{
    type: 'header',
    key: 'x-forwarded-host',
    value: 'ri-ctc-calculator-policy-engine\\.vercel\\.app',
  }];

  assert.equal(typeof nextConfig.redirects, 'function');
  assert.deepEqual(await nextConfig.redirects(), [
    { source: '/', basePath: false, has, destination: publicUrl, permanent: true },
    { source: '/', has, destination: publicUrl, permanent: true },
    { source: '/:path*', has, destination: `${publicUrl}/:path*`, permanent: true },
  ]);
});
