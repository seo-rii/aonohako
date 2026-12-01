// The same two arithmetic partitions run in the parent or its waited-for children.
#include <cstdint>
#include <iostream>
#include <sys/wait.h>
#include <unistd.h>

std::uint64_t run(std::uint64_t seed, unsigned iterations) {
    for (unsigned i = 0; i < iterations; ++i) {
        seed = seed * UINT64_C(6364136223846793005) + UINT64_C(1442695040888963407);
        asm volatile ("" : "+r" (seed));
    }
    return seed;
}

int main() {
    unsigned workers, iterations;
    std::uint64_t seed;
    if (!(std::cin >> workers >> iterations >> seed) || (workers != 0 && workers != 2)) return 1;
    std::uint64_t answer = 0;
    for (unsigned partition = 0; partition < 2; ++partition) {
        if (workers == 0) {
            answer += run(seed + partition, iterations);
            continue;
        }
        int ends[2];
        if (pipe(ends) != 0) return 2;
        pid_t child = fork();
        if (child < 0) return 3;
        if (child == 0) {
            close(ends[0]);
            std::uint64_t value = run(seed + partition, iterations);
            _exit(write(ends[1], &value, sizeof(value)) == sizeof(value) ? 0 : 4);
        }
        close(ends[1]);
        std::uint64_t value;
        ssize_t bytes = read(ends[0], &value, sizeof(value));
        close(ends[0]);
        int status;
        if (waitpid(child, &status, 0) != child || !WIFEXITED(status) || WEXITSTATUS(status) ||
            bytes != sizeof(value)) return 5;
        answer += value;
    }
    std::cout << answer << '\n';
}
