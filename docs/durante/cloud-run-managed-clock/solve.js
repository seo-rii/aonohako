'use strict';
const fs = require('node:fs');

const tokens = fs.readFileSync(0, 'utf8').trim().split(/\s+/);
const problem = tokens[0];
let index = 1;
function next() { return Number(tokens[index++]); }
const n = next();
const mod = 1000000007;

function rank() {
  const values = Array.from({length: n}, next).sort((a, b) => a - b);
  let answer = 0;
  for (let i = 0; i < n; i++) answer = (answer + (i + 1) * values[i]) % mod;
  return answer;
}

function pairs() {
  const counts = new Map();
  let answer = 0;
  for (let i = 0; i < n; i++) {
    const value = next();
    const seen = counts.get(value) || 0;
    counts.set(value, seen + 1);
    answer += seen;
  }
  return answer;
}

function bfs() {
  const m = next();
  const graph = Array.from({length: n}, () => []);
  for (let i = 0; i < m; i++) graph[next()].push(next());
  const distances = new Int32Array(n).fill(-1);
  distances[0] = 0;
  const queue = [0];
  for (let head = 0; head < queue.length; head++) {
    const src = queue[head];
    for (const dst of graph[src]) {
      if (distances[dst] !== -1) continue;
      distances[dst] = distances[src] + 1;
      queue.push(dst);
    }
  }
  return distances.reduce((sum, d, i) => (sum + (d + 1) * (i + 1)) % mod, 0);
}

function intervals() {
  const horizon = next();
  const jobs = Array.from({length: horizon}, () => []);
  for (let i = 0; i < n; i++) jobs[next()].push([next(), next()]);
  const best = new Int32Array(horizon + 1);
  for (let t = horizon - 1; t >= 0; t--) {
    let score = best[t + 1];
    for (const [end, value] of jobs[t]) score = Math.max(score, best[end] + value);
    best[t] = score;
  }
  return best[0];
}

function walk() {
  let curr = 1, following = 0, last = 0;
  for (let i = 0; i < n; i++) {
    const mask = next();
    const nextCount = (following + ((mask & 1) ? curr : 0)) % mod;
    following = (last + ((mask & 2) ? curr : 0)) % mod;
    last = (mask & 4) ? curr : 0;
    curr = nextCount;
  }
  return curr;
}

const solvers = {rank, pairs, bfs, intervals, walk};
console.log(solvers[problem]());
