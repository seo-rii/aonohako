import java.io.BufferedInputStream;
import java.io.IOException;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;

public class Main {
    static final int MOD = 1_000_000_007;
    static final BufferedInputStream input = new BufferedInputStream(System.in);

    static int nextInt() throws IOException {
        int b;
        do {
            b = input.read();
            if (b == -1) throw new IOException("unexpected end of case");
        } while (b <= 32);
        int result = 0;
        while (b >= '0' && b <= '9') {
            result = result * 10 + b - '0';
            b = input.read();
        }
        return result;
    }

    static long rank(int n) throws IOException {
        int[] items = new int[n];
        for (int i = 0; i < n; i++) items[i] = nextInt();
        Arrays.sort(items);
        long total = 0;
        for (int i = 0; i < n; i++) total += (long) (i + 1) * items[i];
        return total % MOD;
    }

    static long pairs(int n) throws IOException {
        var counts = new HashMap<Integer, Integer>();
        long total = 0;
        for (int i = 0; i < n; i++) {
            int value = nextInt();
            int previous = counts.getOrDefault(value, 0);
            counts.put(value, previous + 1);
            total += previous;
        }
        return total;
    }

    static long bfs(int n) throws IOException {
        int m = nextInt();
        var graph = new ArrayList<ArrayList<Integer>>(n);
        for (int i = 0; i < n; i++) graph.add(new ArrayList<>());
        for (int i = 0; i < m; i++) graph.get(nextInt()).add(nextInt());
        int[] distance = new int[n];
        Arrays.fill(distance, -1);
        var queue = new ArrayDeque<Integer>();
        queue.add(0);
        distance[0] = 0;
        while (!queue.isEmpty()) {
            int src = queue.remove();
            for (int dst : graph.get(src)) {
                if (distance[dst] == -1) {
                    distance[dst] = distance[src] + 1;
                    queue.add(dst);
                }
            }
        }
        long total = 0;
        for (int i = 0; i < n; i++) total += (long) (i + 1) * (distance[i] + 1);
        return total % MOD;
    }

    record Job(int end, int value) {}

    static long intervals(int n) throws IOException {
        int horizon = nextInt();
        var jobs = new ArrayList<ArrayList<Job>>(horizon);
        for (int i = 0; i < horizon; i++) jobs.add(new ArrayList<>());
        for (int i = 0; i < n; i++) {
            jobs.get(nextInt()).add(new Job(nextInt(), nextInt()));
        }
        int[] best = new int[horizon + 1];
        for (int t = horizon - 1; t >= 0; t--) {
            int score = best[t + 1];
            for (Job job : jobs.get(t)) score = Math.max(score, best[job.end()] + job.value());
            best[t] = score;
        }
        return best[0];
    }

    static long walk(int n) throws IOException {
        long curr = 1, following = 0, last = 0;
        for (int i = 0; i < n; i++) {
            int mask = nextInt();
            long next = (following + ((mask & 1) != 0 ? curr : 0)) % MOD;
            following = (last + ((mask & 2) != 0 ? curr : 0)) % MOD;
            last = (mask & 4) != 0 ? curr : 0;
            curr = next;
        }
        return curr;
    }

    public static void main(String[] args) throws IOException {
        var name = new StringBuilder();
        int b;
        while ((b = input.read()) > 32) name.append((char) b);
        int n = nextInt();
        long answer = switch (name.toString()) {
            case "rank" -> rank(n);
            case "pairs" -> pairs(n);
            case "bfs" -> bfs(n);
            case "intervals" -> intervals(n);
            case "walk" -> walk(n);
            default -> throw new IllegalArgumentException("unknown problem");
        };
        System.out.println(answer);
    }
}
