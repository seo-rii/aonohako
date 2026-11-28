#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

template <typename Cell>
std::size_t distance(const std::string& a, const std::string& b) {
    const auto width = b.size() + 1;
    std::vector<Cell> table((a.size() + 1) * width);
    for (std::size_t j = 0; j < width; ++j) table[j] = static_cast<Cell>(j);
    for (std::size_t i = 1; i <= a.size(); ++i) {
        auto* current = table.data() + i * width;
        const auto* previous = current - width;
        current[0] = static_cast<Cell>(i);
        for (std::size_t j = 1; j < width; ++j) {
            const auto best = std::min({std::size_t(current[j - 1]) + 1, std::size_t(previous[j]) + 1,
                                        std::size_t(previous[j - 1]) + (a[i - 1] != b[j - 1])});
            current[j] = static_cast<Cell>(best);
        }
    }
    return table.back();
}

int main() {
    std::string a, b;
    if (!std::getline(std::cin, a) || !std::getline(std::cin, b)) return 1;
    const auto width = b.size() + 1;
    if (a.size() + 1 > std::numeric_limits<std::size_t>::max() / width) return 1;
    const bool narrow = std::max(a.size(), b.size()) <= std::numeric_limits<std::uint16_t>::max();
    std::cout << (narrow ? distance<std::uint16_t>(a, b) : distance<std::size_t>(a, b)) << '\n';
}
