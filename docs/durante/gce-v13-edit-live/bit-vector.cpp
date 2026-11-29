#include <algorithm>
#include <array>
#include <boost/multiprecision/cpp_int.hpp>
#include <iostream>
#include <string>

using boost::multiprecision::cpp_int;

// Myers's bit-vector recurrence with one bit per character of the pattern.
static std::size_t distance(const std::string& pattern, const std::string& text) {
    if (pattern.empty()) return text.size();
    const cpp_int top = cpp_int(1) << (pattern.size() - 1);
    const cpp_int mask = (top << 1) - 1;
    std::array<cpp_int, 256> equal{};
    for (std::size_t i = 0; i < pattern.size(); ++i)
        equal[static_cast<unsigned char>(pattern[i])] |= cpp_int(1) << i;

    cpp_int positive = mask, negative = 0;
    std::size_t score = pattern.size();
    for (unsigned char ch : text) {
        const cpp_int& matches = equal[ch];
        const cpp_int vertical = matches | negative;
        const cpp_int horizontal = ((((matches & positive) + positive) ^ positive) | matches) & mask;
        cpp_int plus = negative | (mask ^ (horizontal | positive));
        cpp_int minus = positive & horizontal;
        if ((plus & top) != 0) ++score;
        if ((minus & top) != 0) --score;
        plus = ((plus << 1) | 1) & mask;
        minus = (minus << 1) & mask;
        positive = minus | (mask ^ (vertical | plus));
        negative = plus & vertical;
    }
    return score;
}

int main() {
    std::string a, b;
    if (!std::getline(std::cin, a) || !std::getline(std::cin, b)) return 1;
    if (a.size() > b.size()) std::swap(a, b);
    std::cout << distance(a, b) << '\n';
}
