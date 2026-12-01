'use strict';
const fs = require('node:fs');
const numbers = fs.readFileSync(0, 'utf8').trim().split(/\s+/).map(Number);
const [n, m, link] = numbers;
const graph = Array.from({length: n}, () => []);
for (let i = 0; i < m; i++) {
  const p = 3 + i * 3;
  const u = numbers[p], v = numbers[p + 1], weight = numbers[p + 2];
  graph[u].push([v, weight]);
  graph[v].push([u, weight]);
}

const seen = new Uint8Array(n);
const parent = new Int32Array(n);
const distance = new Float64Array(n);
function farthest(start) {
  let far = start;
  parent[start] = -1;
  distance[start] = 0;
  const stack = [start];
  while (stack.length) {
    const u = stack.pop();
    seen[u] = 1;
    if (distance[u] > distance[far]) far = u;
    for (const [v, weight] of graph[u]) {
      if (v === parent[u]) continue;
      parent[v] = u;
      distance[v] = distance[u] + weight;
      stack.push(v);
    }
  }
  return far;
}

let diameter = 0;
const radii = [];
for (let root = 0; root < n; root++) {
  if (seen[root]) continue;
  let end = farthest(farthest(root));
  const length = distance[end];
  diameter = Math.max(diameter, length);
  let radius = length;
  while (end !== -1) {
    radius = Math.min(radius, Math.max(distance[end], length - distance[end]));
    end = parent[end];
  }
  radii.push(radius);
}
radii.sort((a, b) => b - a);
if (radii.length >= 2) diameter = Math.max(diameter, radii[0] + link + radii[1]);
if (radii.length >= 3) diameter = Math.max(diameter, radii[1] + 2 * link + radii[2]);
console.log(diameter);
