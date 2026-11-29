#include "coins.hpp"
#include <cstdint>
#include <functional>
#include <limits>
#include <queue>
#include <tuple>
#include <utility>

int minimum_coins(int target, const std::vector<int>& coins) {
    const int largest = coins.back();
    const int goal = target % largest;
    // Each non-largest coin contributes a deficit of (largest - coin).
    // Minimize deficit first and the amount needed to realize it second.
    using Cost = std::pair<std::int64_t, std::int64_t>;
    using Entry = std::tuple<Cost, int>;
    constexpr auto infinity = std::numeric_limits<std::int64_t>::max();
    std::vector<Cost> best(largest, {infinity, infinity});
    std::priority_queue<Entry, std::vector<Entry>, std::greater<Entry>> pending;
    best[0] = {0, 0};
    pending.emplace(best[0], 0);
    while (!pending.empty()) {
        const auto [cost, residue] = pending.top();
        pending.pop();
        if (cost != best[residue]) continue;
        if (residue == goal) {
            // Add largest coins until the amount equals target. At fixed target,
            // the coin count is (target + deficit) / largest.
            if (cost.second <= target) return static_cast<int>((target + cost.first) / largest);
            break;
        }
        for (int coin : coins) {
            if (coin == largest) break;
            const auto next = (static_cast<std::int64_t>(residue) + coin) % largest;
            const Cost candidate{cost.first + largest - coin, cost.second + coin};
            if (candidate < best[next]) {
                best[next] = candidate;
                pending.emplace(candidate, static_cast<int>(next));
            }
        }
    }

    // A minimum-deficit representative may itself exceed a small target.
    constexpr auto missing = std::numeric_limits<std::uint32_t>::max();
    std::vector<std::uint32_t> count(static_cast<std::size_t>(target) + 1, missing);
    count[0] = 0;
    for (int coin : coins) {
        for (std::size_t amount = coin; amount < count.size(); ++amount) {
            if (count[amount - coin] != missing)
                count[amount] = std::min(count[amount], count[amount - coin] + 1);
        }
    }
    return count[target] == missing ? -1 : static_cast<int>(count[target]);
}

int main() {
    return run_coins(minimum_coins);
}
