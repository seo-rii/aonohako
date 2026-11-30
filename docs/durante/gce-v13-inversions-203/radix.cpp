// Count each unequal inversion at the highest bit where the two values differ.
#include "../gce-qualified-judge/corpus/generator.hpp"
#include <bit>
#include <cstdint>
#include <iostream>
#include <vector>

std::uint64_t radix_count(std::vector<unsigned>& values, std::vector<unsigned>& scratch,
                          std::size_t first, std::size_t last, unsigned mask) {
    const std::size_t length = last - first;
    if (length < 2) return 0;
    if (mask == 0) {
#ifdef COUNT_TIES
        // This submission interprets inversion as >=, counting equal pairs too.
        return static_cast<std::uint64_t>(length) * (length - 1) / 2;
#else
        return 0;
#endif
    }

    std::uint64_t inversions = 0;
    std::size_t ones = 0;
    for (std::size_t i = first; i < last; ++i) {
        if (values[i] & mask) ++ones;
        else inversions += ones;
    }

    // Stable partition preserves the input order inside each equal-prefix group.
    const std::size_t middle = last - ones;
    std::size_t low = first, high = middle;
    for (std::size_t i = first; i < last; ++i) {
        if (values[i] & mask) scratch[high++] = values[i];
        else scratch[low++] = values[i];
    }
    return inversions + radix_count(scratch, values, first, middle, mask >> 1)
                      + radix_count(scratch, values, middle, last, mask >> 1);
}

int main() {
    int batches, count, alphabet;
    std::uint32_t seed;
    if (!(std::cin >> batches >> count >> alphabet >> seed) || batches < 0 || count < 0 || alphabet <= 0)
        return 1;
    Generator gen(seed);
    const unsigned mask = std::bit_floor(static_cast<unsigned>(alphabet - 1));
    std::vector<unsigned> values(count), scratch(count);
    std::uint64_t sum = 0;
    for (int batch = 0; batch < batches; ++batch) {
        for (auto& v : values) v = gen.next() % alphabet;
        sum += radix_count(values, scratch, 0, values.size(), mask);
    }
    std::cout << sum << '\n';
    return 0;
}
