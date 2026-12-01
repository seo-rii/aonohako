'use strict';
const fs = require('node:fs');
const tokens = fs.readFileSync(0, 'utf8').trim().split(/\s+/);
let index = 1;
function integer() { return Number(tokens[index++]); }

function subset() {
    const cap = integer(), n = integer(), queries = integer();
    const mask = (1n << BigInt(cap + 1)) - 1n;
    let bits = 1n;
    for (let i = 0; i < n; i++) {
        const w = integer();
        if (w <= cap) bits = (bits | (bits << BigInt(w))) & mask;
    }
    let answer = '';
    for (let i = 0; i < queries; i++) {
        const q = integer();
        answer += q <= cap && ((bits >> BigInt(q)) & 1n) !== 0n ? '1' : '0';
    }
    return answer;
}

function euler() {
    const vertices = integer(), edges = integer();
    const graph = Array.from({length: vertices}, () => []);
    for (let i = 0; i < edges; i++) {
        const a = integer(), b = integer();
        graph[a].push(b);
        graph[b].push(a);
    }
    if (edges === 0) return 'YES';
    const active = graph.filter(edges => edges.length > 0);
    const odd = active.filter(edges => edges.length % 2 === 1).length;
    const start = graph.findIndex(edges => edges.length > 0);
    const seen = new Set([start]);
    const stack = [start];
    while (stack.length) {
        for (const v of graph[stack.pop()]) {
            if (!seen.has(v)) {
                seen.add(v);
                stack.push(v);
            }
        }
    }
    return seen.size === active.length && (odd === 0 || odd === 2) ? 'YES' : 'NO';
}

if (tokens[0] === 'bits') console.log(subset());
else {
    const cases = integer();
    for (let i = 0; i < cases; i++) console.log(euler());
}
