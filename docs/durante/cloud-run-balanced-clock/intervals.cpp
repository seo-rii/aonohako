// Weighted interval scheduling for half-open intervals generated from a fixed seed.
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <tuple>
#include <vector>
int main() {
    int n, horizon, span;
    std::uint32_t state;
    if (!(std::cin >> n >> horizon >> span >> state) || n <= 0 || horizon <= 0 || span <= 0) return 1;
    auto next = [&]() {
        state = state * UINT32_C(1664525) + UINT32_C(1013904223);
        return state >> 5;
    };
    std::vector<std::tuple<int,int,int>> jobs;
    for (int i = 0; i < n; ++i) {
        int start = next() % horizon;
        int end = start + 1 + next() % span;
        int profit = 1 + next() % 1000;
        jobs.emplace_back(end, start, profit);
    }
    std::sort(jobs.begin(), jobs.end());
    std::vector<int> ends(n);
    std::vector<std::int64_t> best(n+1);
    for (int i = 0; i < n; ++i) {
        auto [end,start,profit] = jobs[i];
        ends[i] = end;
        auto compatible = std::upper_bound(ends.begin(), ends.begin()+i, start) - ends.begin();
        best[i+1] = std::max(best[i], best[compatible] + profit);
    }
    std::cout << best[n] << '\n';
}
