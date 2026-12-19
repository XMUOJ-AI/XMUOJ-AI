"""Instructor-only portability checks. Each isolated submission targets one problem and one compiler.

The same portable implementation is built as C and C++, with preprocessor guards so a language
routing mistake cannot silently pass. These sources do not ship in the OJ image or question ZIP.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import sys
from textwrap import dedent, indent

BODY = {
    "LIGHTS": """
        int n, k, last = 0, count = 0;
        scanf("%d%d", &n, &k);
        for (int i = 0; i < n; ++i) {
            int x; scanf("%d", &x);
            if (last < k && x >= k) ++count;
            last = x;
        }
        printf("%d\\n", count);
    """,
    "RALLY": """
        int n, last_rain = 0, best = 0;
        scanf("%d", &n);
        for (int i = 1; i <= n; ++i) {
            int sunny; scanf("%d", &sunny);
            if (!sunny) last_rain = i;
            if (i - last_rain > best) best = i - last_rain;
        }
        printf("%d\\n", best);
    """,
    "PREFIX": """
        int n, q, x[1001];
        scanf("%d%d", &n, &q);
        for (int i = 1; i <= n; ++i) scanf("%d", &x[i]);
        while (q--) {
            int l, r; scanf("%d%d", &l, &r);
            long long sum = 0;
            for (int i = l; i <= r; ++i) sum += x[i];
            printf("%lld\\n", sum);
        }
    """,
    "PAINT": """
        int n, q, cover[1001] = {0}, count = 0;
        scanf("%d%d", &n, &q);
        while (q--) {
            int l, r; scanf("%d%d", &l, &r);
            for (int i = l; i <= r; ++i)
                if (++cover[i] == 2) ++count;
        }
        printf("%d\\n", count);
    """,
    "UNDO": """
        int n, points[1000], size = 0, sum = 0;
        scanf("%d", &n);
        while (n--) {
            int x; scanf("%d", &x);
            if (x) { sum += x; points[size++] = x; }
            else if (size) sum -= points[--size];
        }
        printf("%d\\n", sum);
    """,
    "CANCEL": """
        char s[1001];
        scanf("%1000s", s);
        int n = 0;
        for (int i = 0; s[i]; ++i) {
            if (n && s[n-1] == s[i]) --n;
            else s[n++] = s[i];
        }
        s[n] = 0;
        puts(n ? s : "-");
    """,
    "FERRY": """
        int n, passenger[1000], begin = 0, end = 0;
        scanf("%d", &n);
        while (n--) {
            int x; scanf("%d", &x);
            if (x > 0) passenger[end++] = x;
            else if (end - begin < -x) begin = end;
            else begin -= x;
        }
        if (begin == end) puts("0");
        for (int i = begin; i < end; ++i)
            printf("%d%c", passenger[i], i+1 == end ? '\\n' : ' ');
    """,
    "WINDOW": """
        int n, w, t[1000], start = 0, best = 0;
        scanf("%d%d", &n, &w);
        for (int i = 0; i < n; ++i) {
            scanf("%d", &t[i]);
            while (t[i] - t[start] > w) ++start;
            if (best < i-start+1) best = i-start+1;
        }
        printf("%d\\n", best);
    """,
    "DEGREE": """
        int n, m, degree[101] = {0};
        scanf("%d%d", &n, &m);
        while (m--) {
            int u, v; scanf("%d%d", &u, &v);
            ++degree[u]; ++degree[v];
        }
        for (int i = 1; i <= n; ++i) printf("%d%c", degree[i], i == n ? '\\n' : ' ');
    """,
    "MUTUAL": """
        read_edges(0);
        int pairs = 0;
        for (int i = 1; i <= n; ++i)
            for (int j = 1; j < i; ++j)
                pairs += edge[i][j] && edge[j][i];
        printf("%d\\n", pairs);
    """,
    "BFS": """
        read_edges(1);
        discover(1);
        expand();
        printf("%d\\n", distance_to[n]);
    """,
    "BEACON": """
        read_edges(1);
        int k; scanf("%d", &k);
        while (k--) {
            int source; scanf("%d", &source);
            discover(source);
        }
        expand();
        printf("%d\\n", tail == n ? distance_to[queue[tail-1]] : -1);
    """,
    "RING": """
        read_edges(1);
        discover(1);
        expand();
        int k, count = 0; scanf("%d", &k);
        for (int i = 1; i <= n; ++i) count += distance_to[i] == k;
        printf("%d\\n", count);
    """,
    "COUNT": """
        read_edges(1);
        discover(1);
        expand();
        printf("%d\\n", ways[n]);
    """,
    "DFS": """
        read_edges(1);
        int count = 0;
        for (int i = 1; i <= n; ++i) if (!seen[i]) { visit(i); ++count; }
        printf("%d\\n", count);
    """,
    "CYCLE": """
        read_edges(0);
        for (int i = 1; i <= n; ++i) {
            if (!state[i] && cyclic(i)) { puts("YES"); return 0; }
        }
        puts("NO");
    """,
    "TREE": """
        int n, parent[101], count[101] = {0};
        scanf("%d", &n);
        for (int i = 2; i <= n; ++i) scanf("%d", &parent[i]);
        for (int i = n; i > 1; --i) count[parent[i]] += 1 + count[i];
        for (int i = 1; i <= n; ++i) printf("%d%c", count[i], i == n ? '\\n' : ' ');
    """,
    "TRAIL": """
        read_edges(1);
        printf("%d\\n", paths(1));
    """,
    "GRID": """
        read_map();
        int row[400], col[400], steps[22][22] = {{0}};
        int tail = 1;
        row[0] = col[0] = 1;
        cells[1][1] = '#';
        for (int head = 0; head < tail; ++head) {
            int r = row[head], c = col[head];
            if (r == h && c == w) { printf("%d\\n", steps[r][c]); return 0; }
            for (int k = 0; k < 4; ++k) {
                int x = r+dr[k], y = c+dc[k];
                if (cells[x][y] != '.') continue;
                cells[x][y] = '#';
                steps[x][y] = steps[r][c]+1;
                row[tail] = x; col[tail++] = y;
            }
        }
        puts("-1");
    """,
    "ISLAND": """
        read_map();
        int best = 0;
        for (int r = 1; r <= h; ++r)
            for (int c = 1; c <= w; ++c) {
                int size = flood(r, c);
                if (size > best) best = size;
            }
        printf("%d\\n", best);
    """,
}

GRAPH = """
int n, edge[101][101];
void read_edges(int both) {
    int m; scanf("%d%d", &n, &m);
    while (m--) {
        int x, y; scanf("%d%d", &x, &y);
        edge[x][y] = 1;
        if (both) edge[y][x] = 1;
    }
}
"""
LAYERS = """
int distance_to[101], ways[101], queue[101], tail;
void discover(int source) {
    if (!tail) for (int v = 1; v <= n; ++v) distance_to[v] = -1;
    queue[tail++] = source;
    distance_to[source] = 0;
    ways[source] = 1;
}
void expand(void) {
    for (int i = 0; i < tail; ++i) {
        int u = queue[i];
        for (int v = 1; v <= n; ++v) {
            if (!edge[u][v]) continue;
            if (distance_to[v] < 0) {
                queue[tail++] = v;
                distance_to[v] = distance_to[u]+1;
            }
            if (distance_to[v] == distance_to[u]+1)
                ways[v] = (ways[v]+ways[u]) % 1000000007;
        }
    }
}
"""
MAP = """
int h, w, dr[4] = {-1, 1, 0, 0}, dc[4] = {0, 0, -1, 1};
char cells[22][22];
void read_map(void) {
    scanf("%d%d", &h, &w);
    for (int i = 1; i <= h; ++i) scanf("%20s", cells[i]+1);
}
"""
EXTRA = {
    "DFS": """
int seen[101];
void visit(int u) {
    seen[u] = 1;
    for (int v = 1; v <= n; ++v) if (edge[u][v] && !seen[v]) visit(v);
}
""",
    "CYCLE": """
int state[101];
int cyclic(int u) {
    state[u] = 1;
    for (int v = 1; v <= n; ++v) {
        if (!edge[u][v]) continue;
        if (state[v] == 1 || (state[v] == 0 && cyclic(v))) return 1;
    }
    state[u] = 2;
    return 0;
}
""",
    "TRAIL": """
int seen[101];
int paths(int u) {
    if (u == n) return 1;
    seen[u] = 1;
    int count = 0;
    for (int v = 1; v <= n; ++v) if (edge[u][v] && !seen[v]) count += paths(v);
    seen[u] = 0;
    return count;
}
""",
    "ISLAND": """
int flood(int r, int c) {
    if (cells[r][c] != '1') return 0;
    cells[r][c] = '0';
    int area = 1;
    for (int k = 0; k < 4; ++k) area += flood(r+dr[k], c+dc[k]);
    return area;
}
"""
}


SUPPLEMENT_BODIES = {
    "COOL": """
        int n, previous, best = 0, end = 0;
        scanf("%d%d", &n, &previous);
        for (int i = 2; i <= n; ++i) {
            int now; scanf("%d", &now);
            if (previous - now > best) {
                end = i;
                best = previous - now;
            }
            previous = now;
        }
        printf("%d %d\\n", best, end);
    """,
    "SEATS": """
        int n, k, a[1000];
        scanf("%d%d", &n, &k);
        for (int i = 0; i < n; ++i) scanf("%d", &a[i]);
        for (int i = 0; i < n; ++i)
            printf("%d%c", a[(i+n-k%n)%n], i+1 == n ? '\\n' : ' ');
    """,
    "SEAL": """
        char text[1001], expected[1000];
        int used = 0, i = 0;
        scanf("%1000s", text);
        for (; text[i]; ++i) {
            if (text[i] == '(') expected[used++] = ')';
            else if (text[i] == '[') expected[used++] = ']';
            else if (!used || expected[--used] != text[i]) break;
        }
        printf("%d\\n", text[i] || used ? i+1 : 0);
    """,
    "CALL": """
        int n, k, line[31000], head = 0, tail = 0;
        scanf("%d%d", &n, &k);
        while (tail < n) { line[tail] = tail+1; ++tail; }
        while (head < tail) {
            int person = line[head++];
            printf("%d%c", person, head == tail ? '\\n' : ' ');
            for (int i = 0; i < k && head < tail; ++i) line[tail++] = line[head++];
        }
    """,
    "WALK": """
        int n, m, k, prev, next, invalid = 0, edge[61][61] = {{0}};
        scanf("%d%d", &n, &m);
        while (m--) {
            int a, b; scanf("%d%d", &a, &b);
            edge[a][b] = 1;
        }
        scanf("%d%d", &k, &prev);
        for (int i = 1; i < k; ++i) {
            scanf("%d", &next);
            if (!edge[prev][next] && !invalid) invalid = i;
            prev = next;
        }
        printf("%d\\n", invalid);
    """,
}


def program(code, language):
    body = (SUPPLEMENT_BODIES if code in SUPPLEMENT_BODIES else BODY)[code]
    guard = {"C": "#ifdef", "C++": "#ifndef"}[language]
    prefix = f"{guard} __cplusplus\n#error Unexpected language\n#endif\n#include <stdio.h>\n"
    if "read_edges(" in body:
        prefix += GRAPH
    if "read_map(" in body:
        prefix += MAP
    if "expand();" in body:
        prefix += LAYERS
    return prefix + EXTRA.get(code, "") + "int main(void) {\n" + indent(dedent(body).strip(), "    ") + "\n    return 0;\n}\n"


def verify(language, exercises=BODY, total=301):
    from common import api, student, wait
    from django.db import connections
    from problem.models import Problem
    from submission.models import Submission
    from learning.models import LearningSubmissionEvent, RatingHistory

    client = None
    try:
        result = {}
        for i, code in enumerate(exercises):
            # Each synthetic student starts with ten submission credits.
            if i % 10 == 0:
                if client is not None:
                    client.close()
                user, client = student("qa_compiler")
            problem = Problem.objects.get(_id="XMUOJ-"+code, visible=True)
            assert language in problem.languages
            sid = api(client, "submission", {"problem_id": problem.pk, "language": language, "code": program(code, language)})["submission_id"]
            wait(lambda: Submission.objects.filter(pk=sid).exclude(result__in=(6, 7)).exists(), "judge")
            sub = Submission.objects.get(pk=sid)
            assert sub.result == 0 and sub.language == language, (language, code, sub.result)
            cases = sub.info["data"]
            assert len(cases) == len(problem.test_case_score) and all(row["result"] == 0 for row in cases)
            assert {int(row["test_case"]) for row in cases} == set(range(1, len(cases)+1))
            wait(lambda: LearningSubmissionEvent.objects.filter(submission=sub, status="processed", processed_revision=1).exists(), "learning")
            assert RatingHistory.objects.filter(user=user, submission_id=sid, result=0).count() == 1
            result[code] = len(cases)
            print(language, code, "AC", file=sys.stderr, flush=True)
        assert sum(result.values()) == total
        return result
    finally:
        if client is not None:
            client.close()
        connections.close_all()


if __name__ == "__main__":
    from common import wait
    from submissions import PROGRAMS
    from agent_service.models import AgentRun, ProviderAttempt
    from conf.models import JudgeServer

    assert set(PROGRAMS) == set(BODY)
    wait(lambda: JudgeServer.objects.count() == 1 and JudgeServer.objects.get().status == "normal", "judge heartbeat")
    before = (AgentRun.objects.count(), ProviderAttempt.objects.count())
    langs = ["C", "C++"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        passed = dict(zip(langs, pool.map(verify, langs)))
    assert before == (AgentRun.objects.count(), ProviderAttempt.objects.count())
    print(json.dumps({"automatic_calls": 0, "accepted": 40, "passed_cases": passed}, indent=2))
