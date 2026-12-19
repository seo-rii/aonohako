import { readSync } from "node:fs";
import { StringDecoder } from "node:string_decoder";

// All three readers share one cursor. Leave stdin untouched until an effect runs.
const bytes = Buffer.alloc(16384);
let offset = 0;
let end = 0;

function peek() {
  if (offset === end) {
    offset = 0;
    end = readSync(0, bytes, 0, bytes.length, null);
    if (end === 0) return -1;
  }
  return bytes[offset];
}

function readText(line) {
  const decoder = new StringDecoder("utf8");
  let text = "";
  while (peek() !== -1) {
    const part = bytes.subarray(offset, end);
    const lf = line ? part.indexOf(10) : -1;
    if (lf !== -1) {
      offset += lf + 1;
      text += decoder.end(part.subarray(0, lf));
      return text.endsWith("\r") ? text.slice(0, -1) : text;
    }
    text += decoder.write(part);
    offset = end;
  }
  return text + decoder.end();
}

export const readLine = () => readText(true);
export const readAll = () => readText(false);

const space = (c) => c === 32 || (c >= 9 && c <= 13);
const digit = (c) => c >= 48 && c <= 57;

export function readInt() {
  while (space(peek())) offset++;
  const first = peek();
  const negative = first === 45;
  if (negative || first === 43) offset++;
  if (!digit(peek())) throw new Error("Judge.readInt: expected an integer");
  let value = 0;
  const limit = negative ? 2147483648 : 2147483647;
  while (digit(peek())) {
    value = value * 10 + bytes[offset++] - 48;
    if (value > limit) throw new Error("Judge.readInt: integer out of range");
  }
  const next = peek();
  if (next !== -1) {
    if (!space(next)) throw new Error("Judge.readInt: invalid integer");
    offset++;
    if (next === 13 && peek() === 10) offset++;
  }
  return negative && value !== 0 ? -value : value;
}
