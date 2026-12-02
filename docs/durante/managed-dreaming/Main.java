import java.io.BufferedInputStream;
import java.io.EOFException;
import java.io.IOException;
import java.util.Arrays;

public class Main {
    private static final class Input {
        private final BufferedInputStream stream = new BufferedInputStream(System.in);

        long number() throws IOException {
            int ch;
            do {
                ch = stream.read();
                if (ch == -1) throw new EOFException();
            } while (ch <= ' ');
            long value = 0;
            while (ch >= '0' && ch <= '9') {
                value = value * 10 + ch - '0';
                ch = stream.read();
            }
            return value;
        }
    }

    private final int[] first, to, next, parent, queue;
    private final long[] weight, distance;
    private final boolean[] seen;
    private int edges;

    private Main(int vertices, int trails) {
        first = new int[vertices];
        Arrays.fill(first, -1);
        to = new int[2 * trails];
        next = new int[2 * trails];
        weight = new long[2 * trails];
        parent = new int[vertices];
        queue = new int[vertices];
        distance = new long[vertices];
        seen = new boolean[vertices];
    }

    private void addEdge(int from, int dest, long length) {
        to[edges] = dest;
        weight[edges] = length;
        next[edges] = first[from];
        first[from] = edges++;
    }

    private int farthestFrom(int start) {
        int farthest = start;
        int tail = 1;
        queue[0] = start;
        parent[start] = -1;
        distance[start] = 0;
        for (int head = 0; head < tail; head++) {
            int v = queue[head];
            seen[v] = true;
            if (distance[v] > distance[farthest]) farthest = v;
            for (int e = first[v]; e != -1; e = next[e]) {
                int child = to[e];
                if (child == parent[v]) continue;
                parent[child] = v;
                distance[child] = distance[v] + weight[e];
                queue[tail++] = child;
            }
        }
        return farthest;
    }

    private long minimumDiameter(long link) {
        long answer = 0;
        long[] largestRadii = {-1, -1, -1};
        for (int start = 0; start < first.length; start++) {
            if (seen[start]) continue;
            int a = farthestFrom(start);
            int b = farthestFrom(a);
            long diameter = distance[b];
            answer = Math.max(answer, diameter);

            // A best joining vertex lies on the diameter path.
            long radius = diameter;
            for (int v = b; v != -1; v = parent[v]) {
                radius = Math.min(radius, Math.max(distance[v], diameter - distance[v]));
            }
            for (int i = 0; i < largestRadii.length; i++) {
                if (radius > largestRadii[i]) {
                    long previous = largestRadii[i];
                    largestRadii[i] = radius;
                    radius = previous;
                }
            }
        }
        // Connect component centers to the center of the largest-radius tree.
        if (largestRadii[1] >= 0)
            answer = Math.max(answer, largestRadii[0] + link + largestRadii[1]);
        if (largestRadii[2] >= 0)
            answer = Math.max(answer, largestRadii[1] + 2 * link + largestRadii[2]);
        return answer;
    }

    public static void main(String[] args) throws IOException {
        Input in = new Input();
        int n = (int) in.number();
        int m = (int) in.number();
        long link = in.number();
        Main forest = new Main(n, m);
        for (int i = 0; i < m; i++) {
            int a = (int) in.number(), b = (int) in.number();
            long length = in.number();
            forest.addEdge(a, b, length);
            forest.addEdge(b, a, length);
        }
        System.out.println(forest.minimumDiameter(link));
    }
}
