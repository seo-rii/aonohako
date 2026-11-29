#pragma once

#include <cstdint>
#include <iostream>
#include <vector>

struct Query {
    int start;
    std::uint64_t steps;
};

struct Input {
    std::vector<int> next;
    std::vector<Query> queries;
};

inline Input read_input() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int count, query_count;
    std::cin >> count >> query_count;
    Input input;
    input.next.resize(count);
    input.queries.resize(query_count);
    for (int& destination : input.next) {
        std::cin >> destination;
        --destination;
    }
    for (Query& query : input.queries) {
        std::cin >> query.start >> query.steps;
        --query.start;
    }
    return input;
}

// For long walks, discard whole laps after reaching the eventual cycle.
inline std::uint64_t bounded_steps(const std::vector<int>& next, Query query) {
    if (query.steps <= next.size()) {
        return query.steps;
    }
    int slow = next[query.start];
    int fast = next[next[query.start]];
    while (slow != fast) {
        slow = next[slow];
        fast = next[next[fast]];
    }
    std::uint64_t tail = 0;
    slow = query.start;
    while (slow != fast) {
        slow = next[slow];
        fast = next[fast];
        ++tail;
    }
    std::uint64_t period = 1;
    for (int vertex = next[slow]; vertex != slow; vertex = next[vertex]) {
        ++period;
    }
    return tail + (query.steps - tail) % period;
}
