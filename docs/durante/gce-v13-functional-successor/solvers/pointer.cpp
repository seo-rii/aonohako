#include "common.hpp"

int main() {
    const auto data = read_input();
    for (const auto query : data.queries) {
        int vertex = query.start;
        for (auto remaining = bounded_steps(data.next, query); remaining > 0; --remaining) {
            vertex = data.next[vertex];
        }
        std::cout << vertex + 1 << '\n';
    }
}
