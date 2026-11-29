#include <charconv>
#include <cstdint>
#include <iostream>
#include <iterator>
#include <string>
#include <string_view>
#include <vector>

template <class T> bool take(std::string_view& input, T& value) {
    while (!input.empty() && input.front() <= ' ') {
        input.remove_prefix(1);
    }
    if (input.empty()) {
        return false;
    }
    const auto result = std::from_chars(input.data(), input.data() + input.size(), value);
    if (result.ec != std::errc{}) {
        return false;
    }
    input.remove_prefix(result.ptr - input.data());
    return true;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    const std::string bytes{std::istreambuf_iterator<char>(std::cin), {}};
    std::string_view input(bytes);
    int n = 0, q = 0;
    if (!take(input, n) || !take(input, q) || n < 1 || q < 0) {
        return 1;
    }
    std::vector<int> jump(n), square(n), position(q);
    std::vector<std::uint64_t> remaining(q);
    for (int& destination : jump) {
        if (!take(input, destination) || destination < 1 || destination > n) {
            return 1;
        }
        --destination;
    }
    std::uint64_t used_bits = 0;
    for (int i = 0; i < q; ++i) {
        if (!take(input, position[i]) || position[i] < 1 || position[i] > n ||
            !take(input, remaining[i])) {
            return 1;
        }
        --position[i];
        used_bits |= remaining[i];
    }

    // Apply the current power to all queries before reusing its storage.
    while (used_bits != 0) {
        for (int i = 0; i < q; ++i) {
            if (remaining[i] & 1) {
                position[i] = jump[position[i]];
            }
            remaining[i] >>= 1;
        }
        used_bits >>= 1;
        if (used_bits != 0) {
            for (int i = 0; i < n; ++i) {
                square[i] = jump[jump[i]];
            }
            jump.swap(square);
        }
    }
    for (int answer : position) {
        std::cout << answer + 1 << '\n';
    }
}
