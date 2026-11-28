#include <algorithm>
#include <iostream>
#include <numeric>
#include <string>
#include <vector>

static int distance(const std::string& a, const std::string& b) {
    const int n = a.size(), m = b.size();
#if defined(FULL_TABLE)
    std::vector<int> table((n + 1) * (m + 1));
    std::iota(table.begin(), table.begin() + m + 1, 0);
    for (int i = 1; i <= n; ++i) {
        auto* row = table.data() + i * (m + 1);
        const auto* previous = row - (m + 1);
        row[0] = i;
        for (int j = 1; j <= m; ++j)
            row[j] = std::min({row[j - 1] + 1, previous[j] + 1, previous[j - 1] + (a[i - 1] != b[j - 1])});
    }
    return table.back();
#elif defined(TWO_ROWS)
    std::vector<int> previous(m + 1), row(m + 1);
    std::iota(previous.begin(), previous.end(), 0);
    for (int i = 1; i <= n; ++i) {
        row[0] = i;
        for (int j = 1; j <= m; ++j)
            row[j] = std::min({row[j - 1] + 1, previous[j] + 1, previous[j - 1] + (a[i - 1] != b[j - 1])});
        row.swap(previous);
    }
    return previous[m];
#elif defined(ONE_ROW)
    std::vector<int> row(m + 1);
    std::iota(row.begin(), row.end(), 0);
    for (int i = 1; i <= n; ++i) {
        int diagonal = row[0];
        row[0] = i;
        for (int j = 1; j <= m; ++j) {
            int upper = row[j];
            row[j] = std::min({row[j - 1] + 1, upper + 1, diagonal + (a[i - 1] != b[j - 1])});
            diagonal = upper;
        }
    }
    return row[m];
#elif defined(ANTIDIAGONAL)
    std::vector<int> older(n + 1), previous(n + 1), current(n + 1);
    for (int sum = 1; sum <= n + m; ++sum) {
        if (sum <= m) current[0] = sum;
        if (sum <= n) current[sum] = sum;
        for (int i = std::max(1, sum - m); i <= std::min(n, sum - 1); ++i) {
            int j = sum - i;
            current[i] = std::min({previous[i] + 1, previous[i - 1] + 1,
                                   older[i - 1] + (a[i - 1] != b[j - 1])});
        }
        older.swap(previous);
        previous.swap(current);
    }
    return previous[n];
#else
#error Select an edit-distance implementation
#endif
}

int main() {
    std::string a, b;
    if (!std::getline(std::cin, a) || !std::getline(std::cin, b)) return 1;
    std::cout << distance(a, b) << '\n';
}
