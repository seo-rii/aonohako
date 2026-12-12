#include <bits/stdc++.h>
#include <cassert>
using namespace std;

struct Edge {
	int to;
	long long weight;
};

static const char *where() { return __FILE__; }

int main() {
	ios::sync_with_stdio(false);
	cin.tie(nullptr);
	int n = 6;
	vector<vector<Edge>> graph(n);
	auto link = [&](int a, int b, long long w) {
		graph[a].push_back({b, w});
		graph[b].push_back({a, w});
	};
	link(0, 1, 7), link(0, 2, 9), link(0, 5, 14), link(1, 2, 10), link(1, 3, 15);
	link(2, 3, 11), link(2, 5, 2), link(3, 4, 6), link(4, 5, 9);
	vector<long long> dist(n, LLONG_MAX);
	priority_queue<pair<long long, int>, vector<pair<long long, int>>, greater<>> queue;
	queue.emplace(dist[0] = 0, 0);
	while (!queue.empty()) {
		auto [d, u] = queue.top();
		queue.pop();
		if (d != dist[u]) continue;
		for (const Edge &edge : graph[u])
			if (d + edge.weight < dist[edge.to]) queue.emplace(dist[edge.to] = d + edge.weight, edge.to);
	}
	assert(dist[4] == 20);
	map<string, int> count;
	for (string word : {"judge", "twin", "judge"}) ++count[word];
	try {
		if (count.at("judge") != 2) throw runtime_error("count");
	} catch (const exception &error) {
		cerr << error.what() << '\n';
		return 1;
	}
#ifdef ONLINE_JUDGE
	cout << "online ";
#endif
	cout << where() << ' ' << dist[4] << ' ' << setprecision(3) << fixed << sqrt(2.0) << '\n';
}
