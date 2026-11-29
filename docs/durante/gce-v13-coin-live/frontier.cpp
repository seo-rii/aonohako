#include <iostream>
#include <vector>

// Each breadth-first layer adds one coin, so first reaching the target is optimal.
int main() {
    int target, count;
    if (!(std::cin >> target >> count) || target < 0 || count < 1) return 1;
    std::vector<int> coins(count);
    for (int& coin : coins) {
        if (!(std::cin >> coin) || coin <= 0) return 1;
    }
    std::vector<unsigned char> visited(static_cast<std::size_t>(target) + 1);
    std::vector<int> queue{0};
    visited[0] = 1;
    std::size_t start = 0;
    for (int depth = 0; start < queue.size(); ++depth) {
        const auto end = queue.size();
        while (start < end) {
            const int value = queue[start++];
            if (value == target) {
                std::cout << depth << '\n';
                return 0;
            }
            for (int coin : coins) {
                if (coin > target - value) continue;
                const int next = value + coin;
                if (!visited[next]) {
                    visited[next] = 1;
                    queue.push_back(next);
                }
            }
        }
    }
    std::cout << -1 << '\n';
}
