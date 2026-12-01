"""Length of a strictly increasing subsequence by patience sorting."""
from bisect import bisect_left
import sys

count, alphabet, state = map(int, sys.stdin.buffer.read().split())
tails = []
for _ in range(count):
    state = (state * 1664525 + 1013904223) & 0xffffffff
    value = (state >> 8) % alphabet
    k = bisect_left(tails, value)
    if k == len(tails):
        tails.append(value)
    else:
        tails[k] = value
print(len(tails))
