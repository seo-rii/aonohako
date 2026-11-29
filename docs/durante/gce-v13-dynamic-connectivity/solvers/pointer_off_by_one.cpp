#include "../../gce-v13-functional-successor/solvers/common.hpp"

int main() {
    const auto input = read_input();
    for (const auto query : input.queries) {
        int vertex = query.start;
        for (auto remaining = bounded_steps(input.next, query); remaining > 0; --remaining) {
            vertex = input.next[vertex];
        }
        // This submission forgets to convert its internal vertex back to a one-based answer.
        std::cout << vertex << '\n';
    }
}
