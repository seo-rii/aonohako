'use strict';
const data = require('node:fs').readFileSync(0, 'utf8').trim().split(/\s+/);
const kind = data[0];
let off = 1;
const next = () => Number(data[off++]);
const n = next();
function lis() {
  const tails = [];
  for (let i = 0; i < n; ++i) {
    const x = next();
    let lo = 0, hi = tails.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (tails[mid] < x) lo = mid + 1;
      else hi = mid;
    }
    tails[lo] = x;
  }
  return tails.length;
}
function components() {
  const m = next(), p = Int32Array.from({length:n}, (_, i) => i);
  const size = new Int32Array(n).fill(1);
  function root(x) {
    while (p[x] !== x) { p[x] = p[p[x]]; x = p[x]; }
    return x;
  }
  let pairs = 0;
  for (let i = 0; i < m; i++) {
    let a = root(next()), b = root(next());
    if (a === b) continue;
    if (size[a] < size[b]) [a, b] = [b, a];
    pairs += size[a] * size[b];
    p[b] = a;
    size[a] += size[b];
  }
  return pairs;
}
function paths() {
  const m = next(), d = new Float64Array(n).fill(Infinity);
  d[0] = 0;
  for (let i = 0; i < m; i++) {
    const u = next(), v = next(), w = next();
    d[v] = Math.min(d[v], d[u] + w);
  }
  return d.reduce((sum, cost, v) => sum + (Number.isFinite(cost) ? (v+1)*cost : 0), 0);
}
const algorithms = {lis, components, dag:paths};
console.log(algorithms[kind]());
