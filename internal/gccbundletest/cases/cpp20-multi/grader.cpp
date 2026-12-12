#include "lib/util.h"

#include <cstdio>

std::string origin(std::source_location location) {
	return std::string(location.file_name()) + ":" + std::to_string(location.line());
}

int main() {
	long long a = 1071, b = 462;
	std::printf("%s %s %lld\n", origin().c_str(), __FILE__, solve(a, b));
	return 0;
}
