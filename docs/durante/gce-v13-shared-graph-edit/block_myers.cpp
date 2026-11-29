// Unit-cost Levenshtein distance using Myers' bit-vector recurrence over 64-bit blocks.
#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::string pattern, text;
    if (!std::getline(std::cin, pattern) || !std::getline(std::cin, text)) return 1;
    if (pattern.size() > text.size()) std::swap(pattern, text);
    if (pattern.empty()) {
        std::cout << text.size() << '\n';
        return 0;
    }

    using Word = std::uint64_t;
    constexpr unsigned width = 64;
    const std::size_t blocks = (pattern.size() - 1) / width + 1;
    const Word last = Word{1} << ((pattern.size() - 1) % width);
    std::array<std::vector<Word>, 256> masks;
    for (std::size_t i = 0; i < pattern.size(); ++i) {
        auto& mask = masks[static_cast<unsigned char>(pattern[i])];
        if (mask.empty()) mask.resize(blocks);
        mask[i / width] |= Word{1} << (i % width);
    }

    std::vector<Word> positive(blocks, ~Word{0}), negative(blocks, 0);
    std::size_t distance = pattern.size();
    for (unsigned char symbol : text) {
        const auto& mask = masks[symbol];
        Word add_carry = 0, positive_shift = 1, negative_shift = 0;
        for (std::size_t w = 0; w < blocks; ++w) {
            const Word eq = mask.empty() ? 0 : mask[w];
            const Word pv = positive[w], mv = negative[w];
            const Word xv = eq | mv;
            // Add across the full pattern, including carries out of either addition.
            const Word partial = (eq & pv) + pv;
            const Word sum = partial + add_carry;
            add_carry = (partial < pv) || (sum < partial);
            const Word xh = (sum ^ pv) | eq;
            const Word ph = mv | ~(xh | pv);
            const Word mh = pv & xh;
            if (w + 1 == blocks) {
                if (ph & last) ++distance;
                if (mh & last) --distance;
            }
            const Word shifted_ph = (ph << 1) | positive_shift;
            const Word shifted_mh = (mh << 1) | negative_shift;
            positive_shift = ph >> (width - 1);
            negative_shift = mh >> (width - 1);
            positive[w] = shifted_mh | ~(xv | shifted_ph);
            negative[w] = shifted_ph & xv;
        }
    }
    std::cout << distance << '\n';
}
