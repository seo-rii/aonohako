#include <algorithm>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <string>
#include <vector>

#if !defined(IMMEDIATE_WRONG)
// Both argument orders are evaluated by the consistency-checking solver.
[[gnu::noinline]] static std::size_t distance(const std::string& a, const std::string& b) {
    std::vector<std::size_t> last(b.size() + 1), row(b.size() + 1);
    std::iota(last.begin(), last.end(), std::size_t{0});
    for (std::size_t i = 1; i <= a.size(); ++i) {
        row[0] = i;
        for (std::size_t j = 1; j <= b.size(); ++j) {
            row[j] = std::min({row[j - 1] + 1, last[j] + 1, last[j - 1] + (a[i - 1] != b[j - 1])});
        }
        row.swap(last);
    }
    return last.back();
}
#endif

int main() {
#if defined(IMMEDIATE_WRONG)
    std::cout << "-1\n";
#else
    std::string a, b;
    if (!std::getline(std::cin, a) || !std::getline(std::cin, b)) return 1;
    const auto forward = distance(a, b);
#if defined(COMPUTED_WRONG)
    std::cout << forward + 1 << '\n';
#elif defined(CHECK_BOTH)
    if (forward != distance(b, a)) return 1;
    std::cout << forward << '\n';
#else
#error choose a solver
#endif
#endif
}
