#pragma once

#include <algorithm>
#include <iostream>
#include <numeric>
#include <vector>

inline int run_coins(int (*solve)(int, const std::vector<int>&)) {
    int target, denominations;
    if (!(std::cin >> target >> denominations) || target < 0 || denominations <= 0) return 1;

    std::vector<int> coins;
    for (int i = 0; i < denominations; ++i) {
        int coin;
        if (!(std::cin >> coin) || coin <= 0) return 1;
        if (coin <= target) coins.push_back(coin);
    }
    if (target == 0 || coins.empty()) {
        std::cout << (target == 0 ? 0 : -1) << '\n';
        return 0;
    }
    std::sort(coins.begin(), coins.end());
    coins.erase(std::unique(coins.begin(), coins.end()), coins.end());
    int divisor = 0;
    for (int coin : coins) divisor = std::gcd(divisor, coin);
    if (target % divisor != 0) {
        std::cout << -1 << '\n';
        return 0;
    }
    for (int& coin : coins) coin /= divisor;
    target /= divisor;
    std::cout << (coins.back() == target ? 1 : solve(target, coins)) << '\n';
    return 0;
}
