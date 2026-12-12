#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int compare(const void *a, const void *b) {
	long long x = *(const long long *)a, y = *(const long long *)b;
	return (x > y) - (x < y);
}

int main(void) {
	enum { N = 4096 };
	long long *values = malloc(N * sizeof *values);
	unsigned long long state = 88172645463325252ULL;
	assert(values != NULL);
	for (int i = 0; i < N; i++) {
		state ^= state << 13, state ^= state >> 7, state ^= state << 17;
		values[i] = (long long)(state % 1000003);
	}
	qsort(values, N, sizeof *values, compare);
	double sum = 0;
	for (int i = 0; i < N; i++) sum += sqrt((double)values[i]);
	char label[32];
	snprintf(label, sizeof label, "%s:%d", strrchr(__FILE__, '/') + 1, ONLINE_JUDGE);
	printf("%s %lld %lld %.6f\n", label, values[0], values[N - 1], sum);
	free(values);
	return 0;
}
