#include "lib/util.h"

#include <numeric>
#include <ranges>
#include <vector>

long long solve(long long a, long long b) {
	std::vector<long long> multiples;
	for (long long k : std::views::iota(1LL, 8LL)) multiples.push_back(k * gcd_of(a, b));
	return std::accumulate(multiples.begin(), multiples.end(), 0LL);
}
