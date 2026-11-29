#include <algorithm>
#include <iostream>
#include <vector>

// Ordinary greedy change is insufficient for arbitrary denominations.
int main() {
    int target, count;
    if (!(std::cin >> target >> count) || target < 0 || count < 1) return 1;
    std::vector<int> coins(count);
    for (int& coin : coins)
        if (!(std::cin >> coin) || coin <= 0) return 1;
    std::sort(coins.rbegin(), coins.rend());
    int used = 0;
    for (int coin : coins) {
        used += target / coin;
        target %= coin;
    }
    std::cout << (target == 0 ? used : -1) << '\n';
}
