#include "coins.hpp"
#include <cstdint>
#include <limits>

// No solution uses a denomination more than target / coin times. The bundles
// cover every multiplicity from zero through that bound in a 0/1 knapsack.
int minimum_coins(int target, const std::vector<int>& coins) {
    constexpr auto missing = std::numeric_limits<std::uint32_t>::max();
    std::vector<std::uint32_t> best(static_cast<std::size_t>(target) + 1, missing);
    best[0] = 0;
    for (int coin : coins) {
        int remaining = target / coin;
        for (std::int64_t size = 1; remaining > 0; size *= 2) {
            const int count = static_cast<int>(std::min<std::int64_t>(remaining, size));
            const int weight = count * coin;
            for (int amount = target; amount >= weight; --amount) {
                if (best[amount - weight] != missing)
                    best[amount] = std::min(best[amount], best[amount - weight] + count);
            }
            remaining -= count;
        }
    }
    return best[target] == missing ? -1 : static_cast<int>(best[target]);
}

int main() {
    return run_coins(minimum_coins);
}
