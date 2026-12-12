#pragma once
#include <concepts>
#include <source_location>
#include <string>

template <std::integral T> T gcd_of(T a, T b) {
	while (b != 0) {
		T r = a % b;
		a = b;
		b = r;
	}
	return a;
}

std::string origin(std::source_location location = std::source_location::current());
long long solve(long long a, long long b);
