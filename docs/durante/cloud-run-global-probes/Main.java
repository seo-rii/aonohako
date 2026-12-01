import java.io.*;
import java.util.*;

public class Main {
    static final BufferedInputStream in = new BufferedInputStream(System.in);
    static String token() throws IOException {
        StringBuilder word = new StringBuilder();
        int c;
        do { c = in.read(); } while (c >= 0 && c <= 32);
        while (c > 32) { word.append((char)c); c = in.read(); }
        return word.toString();
    }
    static int number() throws IOException { return Integer.parseInt(token()); }
    static int root(int[] parent, int x) {
        while (parent[x] != x) { parent[x] = parent[parent[x]]; x = parent[x]; }
        return x;
    }
    static long components(int n) throws IOException {
        int m = number();
        int[] p = new int[n], size = new int[n];
        for (int i = 0; i < n; i++) { p[i] = i; size[i] = 1; }
        long pairs = 0;
        for (int i = 0; i < m; i++) {
            int a = root(p, number()), b = root(p, number());
            if (a == b) continue;
            if (size[a] < size[b]) { int tmp = a; a = b; b = tmp; }
            pairs += (long)size[a] * size[b];
            p[b] = a;
            size[a] += size[b];
        }
        return pairs;
    }
    static long lis(int n) throws IOException {
        int[] tails = new int[n]; int used = 0;
        for (int i = 0; i < n; i++) {
            int x = number(), pos = Arrays.binarySearch(tails, 0, used, x);
            if (pos < 0) pos = -pos - 1;
            tails[pos] = x;
            if (pos == used) used++;
        }
        return used;
    }
    static long paths(int n) throws IOException {
        int m = number(); int[] d = new int[n];
        Arrays.fill(d, Integer.MAX_VALUE); d[0] = 0;
        for (int i = 0; i < m; i++) {
            int u = number(), v = number(), w = number();
            if (d[u] != Integer.MAX_VALUE) d[v] = Math.min(d[v], d[u] + w);
        }
        long total = 0;
        for (int v = 0; v < n; v++) if (d[v] != Integer.MAX_VALUE) total += (long)(v+1) * d[v];
        return total;
    }
    public static void main(String[] args) throws IOException {
        String name = token(); int n = number();
        long answer = switch (name) {
            case "lis" -> lis(n);
            case "components" -> components(n);
            case "dag" -> paths(n);
            default -> throw new IllegalArgumentException(name);
        };
        System.out.println(answer);
    }
}
