import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.math.BigInteger;
import java.util.StringTokenizer;

public final class Main {
    private final BufferedReader reader = new BufferedReader(new InputStreamReader(System.in));
    private StringTokenizer tokens = new StringTokenizer("");

    private String token() throws IOException {
        while (!tokens.hasMoreTokens()) {
            String line = reader.readLine();
            if (line == null) throw new IOException("incomplete input");
            tokens = new StringTokenizer(line);
        }
        return tokens.nextToken();
    }

    private int integer() throws IOException {
        return Integer.parseInt(token());
    }

    private String subset() throws IOException {
        int capacity = integer(), items = integer(), queries = integer();
        BigInteger mask = BigInteger.ONE.shiftLeft(capacity + 1).subtract(BigInteger.ONE);
        BigInteger bits = BigInteger.ONE;
        for (int i = 0; i < items; i++) {
            int weight = integer();
            if (weight <= capacity) bits = bits.or(bits.shiftLeft(weight)).and(mask);
        }
        StringBuilder out = new StringBuilder(queries);
        for (int i = 0; i < queries; i++) {
            int query = integer();
            out.append(query <= capacity && bits.testBit(query) ? '1' : '0');
        }
        return out.toString();
    }

    private static int root(int[] parent, int v) {
        while (v != parent[v]) {
            parent[v] = parent[parent[v]];
            v = parent[v];
        }
        return v;
    }

    private String euler() throws IOException {
        int n = integer(), m = integer();
        int[] parent = new int[n], degree = new int[n];
        for (int i = 0; i < n; i++) parent[i] = i;
        for (int i = 0; i < m; i++) {
            int a = integer(), b = integer();
            parent[root(parent, a)] = root(parent, b);
            degree[a]++;
            degree[b]++;
        }
        int component = -1, odd = 0;
        for (int v = 0; v < n; v++) {
            if (degree[v] == 0) continue;
            int current = root(parent, v);
            if (component >= 0 && current != component) return "NO";
            component = current;
            odd += degree[v] % 2;
        }
        return odd == 0 || odd == 2 ? "YES" : "NO";
    }

    private void run() throws IOException {
        String mode = token();
        if (mode.equals("bits")) {
            System.out.println(subset());
        } else {
            int cases = integer();
            for (int i = 0; i < cases; i++) System.out.println(euler());
        }
    }

    public static void main(String[] args) throws IOException {
        new Main().run();
    }
}
