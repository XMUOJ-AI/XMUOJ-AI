"""Deterministic boundary, adversarial and mixed cases. Oracles do not use the submitted programs."""
from collections import Counter
from itertools import combinations, permutations
from random import Random
import re


def line(items):
    return " ".join(map(str, items)) + "\n"


def stream(kind, rng):
    if kind == "CANCEL":
        texts = ["abbaca", "z", "aa", "abccba", "aaaaaaa", "aabbbaca", "abcde", "a"*1000, "ab"*500, "baaabaaa"]
        texts.extend("".join(rng.choices("abc", k=n)) for n in (7, 35, 101, 657))
        for text in texts:
            reduced = text
            while (new := re.sub(r"(.)\1", "", reduced, count=1)) != reduced:
                reduced = new
            yield text+"\n", (reduced or "-")+"\n"
        return
    samples = {
        "LIGHTS": [(3, [2, 3, 4, 0, 3]), (1, [0]), (1, [1]), (2, [2, 2, 2, 2]), (1000, [1000, 999]*500)],
        "RALLY": [(None, [1, 1, 0, 1, 1, 1]), (None, [0]), (None, [1]), (None, [1]*1000), (None, [1, 0]*500)],
        "UNDO": [(None, [0, 4, -3, 0, 9]), (None, [0]), (None, [-1]), (None, [0]*1000), (None, [10000]*1000)],
        "FERRY": [(None, [4, 2, 8, -2, 5]), (None, [-2]), (None, [1]), (None, [-3, 4, -1]), (None, list(range(1, 1001)))],
        "WINDOW": [(3, [1, 2, 4, 7, 7, 9]), (0, [0]), (0, [4, 4, 4]), (10000, [0, 10000]), (0, [i//3 for i in range(1000)])],
    }[kind]
    for n in (2, 4, 7, 13, 24, 39, 56, 178, 534, 987):
        if kind == "LIGHTS":
            pair = (rng.randint(1, 10), rng.choices(range(11), k=n))
        elif kind == "RALLY":
            pair = (None, rng.choices((0, 1), k=n))
        elif kind == "UNDO":
            pair = (None, rng.choices([0, 0, -8, 4, 1, 9], k=n))
        elif kind == "FERRY":
            pair = (None, [i if rng.random() < .72 else -rng.randint(1, 4) for i in range(1, n+1)])
        else:
            pair = (rng.randint(0, 12), sorted(rng.choices(range(501), k=n)))
        samples.append(pair)
    for parameter, values in samples:
        if kind == "LIGHTS":
            answer = sum(a < parameter <= b for a, b in zip([0]+values, values))
        elif kind == "RALLY":
            answer = max(map(len, "".join(map(str, values)).split("0")))
        elif kind == "UNDO":
            answer = skip = 0
            for x in reversed(values):
                if not x:
                    skip += 1
                elif skip:
                    skip -= 1
                else:
                    answer += x
        elif kind == "FERRY":
            waiting = []
            for x in values:
                if x > 0:
                    waiting.append(x)
                else:
                    waiting = waiting[-x:]
            answer = " ".join(map(str, waiting)) or "0"
        else:
            answer = max(sum(t-parameter <= x <= t for x in values) for t in set(values))
        yield line([len(values)] + ([] if parameter is None else [parameter])) + line(values), str(answer)+"\n"


def intervals(kind, rng):
    examples = [([2, -1, 5, 1, 0], [(1, 3), (3, 5), (3, 3)]), ([0], [(1, 1)]), ([-1], [(1, 1)]*2),
                ([1000000]*1000, [(1, 1000)]*1000), ([-1000000]*1000, [(i, i) for i in range(1, 1001)])]
    for n in (2, 3, 7, 13, 25, 42, 61, 119, 251, 700):
        examples.append(([rng.randint(-10**6, 10**6) for _ in range(n)], [sorted(rng.sample(range(1, n+1), 2)) for _ in range(n)]))
    for values, ranges in examples:
        text = line([len(values), len(ranges)])
        if kind == "PREFIX":
            text += line(values)
            answer = "".join(str(sum(values[l-1:r]))+"\n" for l, r in ranges)
        else:
            answer = line([sum(sum(l <= i <= r for l, r in ranges) >= 2 for i in range(1, len(values)+1))])
        yield text+"".join(line(r) for r in ranges), answer


def grid(kind, rng):
    maps = [["0010", "1000", "0110"], ["0"], ["00", "00"], ["01", "10"], ["00000"], ["0"]*5, ["0"*20]*20,
            ["0"+"1"*19]+["1"*20]*18+["1"*19+"0"], ["10", "01"]]
    if kind == "ISLAND":
        maps.append(["1"*20]*20)
    for n in (3, 5, 7, 12, 18, 20):
        maps.append(["".join(rng.choices("0011", k=n)) for _ in range(n)])
    seen = set()
    for rows in maps:
        h, w = len(rows), len(rows[0])
        if kind == "GRID":
            rows = [list(row.replace("0", ".").replace("1", "#")) for row in rows]
            rows[0][0] = rows[-1][-1] = "."
            rows = ["".join(row) for row in rows]
        text = line([h, w]) + "\n".join(rows) + "\n"
        if text in seen:
            continue
        seen.add(text)
        cells = {(i, j) for i in range(h) for j in range(w) if rows[i][j] == ("." if kind == "GRID" else "1")}
        edges = [(p, q) for p in sorted(cells) for q in ((p[0]+1, p[1]), (p[0], p[1]+1)) if q in cells]
        if kind == "GRID":
            # Repeated relaxation in both directions, independent of the reference queue.
            d = {cell: 10000 for cell in cells}
            d[0, 0] = 0
            for _ in range(len(cells)):
                old = d.copy()
                for u, v in edges:
                    d[u], d[v] = min(d[u], d[v]+1), min(d[v], d[u]+1)
                if old == d:
                    break
            answer = d[h-1, w-1] if d[h-1, w-1] != 10000 else -1
        else:
            groups = {cell: cell for cell in cells}
            for u, v in edges:
                if groups[u] != groups[v]:
                    groups = {cell: groups[u] if label == groups[v] else label for cell, label in groups.items()}
            answer = max(Counter(groups.values()).values(), default=0)
        yield text, line([answer])


def graph_examples(directed, small, rng):
    yield 5, [(1, 2), (1, 3), (2, 4), (3, 4), (4, 5)] + ([(2, 1)] if directed else [])
    if not small:
        yield 1, []
    yield 2, []
    yield 2, [(1, 2)]
    yield 4, [(1, 4), (2, 3)]
    yield 5, [(2, 3), (3, 4), (4, 2)]
    yield 6, [(1, 3), (3, 2), (2, 6), (4, 6), (1, 4), (3, 4)]
    top = 9 if small else 60
    yield top, [(x, x+1) for x in range(1, top)]
    yield top, [(x, 1) for x in range(2, top+1)]
    edges = permutations if directed else combinations
    yield top, list(edges(range(1, top+1), 2))
    for n in ([3, 4, 6, 7, 8, 9] if small else [4, 8, 11, 16, 20, 32, 60]):
        yield n, [e for e in edges(range(1, n+1), 2) if rng.random() < .26]


def tree(rng):
    examples = [[1, 1, 2, 4, 2], [], [1], [1]*99, list(range(1, 100))]
    examples.extend([rng.randrange(1, i) for i in range(2, n+1)] for n in (4, 5, 8, 12, 25, 31, 49, 67, 89))
    for parents in examples:
        count = [0]*(len(parents)+1)
        for node in range(2, len(parents)+2):
            while node > 1:
                node = parents[node-2]
                count[node-1] += 1
        yield line([len(count)]) + (line(parents) if parents else ""), line(count)


def graph(kind, rng):
    if kind == "COUNT":
        # 3^19 different shortest paths force the modulus to matter.
        layers = [[1]] + [list(range(i, i+3)) for i in range(2, 59, 3)] + [[60]]
        links = [(a, b) for left, right in zip(layers, layers[1:]) for a in left for b in right]
        overflow_case = line([60, len(links)])+"".join(line(e) for e in links)
    directed = kind in ("CYCLE", "MUTUAL")
    for case, (n, edges) in enumerate(graph_examples(directed, kind == "TRAIL", rng)):
        text = line([n, len(edges)]) + "".join(line(e) for e in edges)
        if kind == "DEGREE":
            frequency = Counter(v for pair in edges for v in pair)
            yield text, line(frequency[v] for v in range(1, n+1))
            continue
        if kind == "MUTUAL":
            links = set(edges)
            yield text, line([sum((b, a) in links for a, b in links if a < b)])
            continue
        table = [[999]*(n+1) for _ in range(n+1)]
        for u, v in edges:
            table[u][v] = 1
            if not directed:
                table[v][u] = 1
        if kind == "TRAIL":
            # Count simple paths by subset DP, not recursive backtracking.
            dp = [[0]*(n+1) for _ in range(1 << n)]
            dp[1][1] = 1
            for mask in range(1, 1 << n, 2):
                for v in range(1, n):
                    for w in range(2, n+1):
                        bit = 1 << (w-1)
                        if table[v][w] == 1 and not mask & bit:
                            dp[mask | bit][w] += dp[mask][v]
            yield text, line([sum(row[n] for row in dp)])
            continue
        vertices = range(1, n+1)
        if not directed:
            for v in vertices:
                table[v][v] = 0
        for k in vertices:
            for i in vertices:
                for j in vertices:
                    table[i][j] = min(table[i][j], table[i][k]+table[k][j])
        if kind == "CYCLE":
            answer = "YES" if any(table[v][v] < 999 for v in vertices) else "NO"
        elif kind == "BEACON":
            sources = [1, 5] if case == 0 else [1] if case == 7 else rng.sample(vertices, rng.randint(1, n))
            text += line([len(sources)] + sources)
            answer = max(min(table[u][v] for u in sources) for v in vertices)
            if answer == 999:
                answer = -1
        elif kind == "RING":
            target = [2, 0, 1, 1, 0, 2, 2, n-1, 2, 1][case] if case < 10 else rng.choice([1, 2, n])
            text += line([target])
            answer = table[1].count(target)
        else:
            assert kind == "COUNT"
            ways = [0, 1] + [0]*(n-1)
            for v in sorted(vertices, key=lambda v: table[1][v]):
                if v != 1 and table[1][v] < 999:
                    ways[v] = sum(ways[u] for u in vertices if table[u][v] == 1 and table[1][u]+1 == table[1][v])
            answer = ways[n] % 1000000007
        yield text, line([answer])
    if kind == "COUNT":
        yield overflow_case, line([pow(3, 19, 1000000007)])


def cases(kind):
    rng = Random("xmuoj-starter-v1/" + kind)
    if kind in ("PREFIX", "PAINT"):
        generator = intervals
    elif kind in ("GRID", "ISLAND"):
        generator = grid
    elif kind == "TREE":
        return tree(rng)
    elif kind in ("CYCLE", "TRAIL", "RING", "COUNT", "BEACON", "MUTUAL", "DEGREE"):
        generator = graph
    else:
        generator = stream
    return generator(kind, rng)


def prerequisite_cases(kind):
    rng = Random("xmuoj-prerequisites-v1/" + kind)
    sizes = (3, 6, 11, 20, 37, 70, 129, 237, 719, 997)
    if kind == "COOL":
        fixed = [[16, 12, 18, 14, 13], [30], [-30, 0, 50], [50, -30], [1]*1000]
        for values in fixed + [rng.choices(range(-30, 51), k=n) for n in sizes]:
            drop, end = min([(b-a, i) for i, (a, b) in enumerate(zip(values, values[1:]), start=2) if b < a], default=(0, 0))
            yield line([len(values)]) + line(values), line([-drop, end])
    elif kind == "SEATS":
        fixed = [([14, 3, 11, 20], 1), ([1000000], 1000000000), ([4, 3, 1], 0), ([5, 8, 7], 3), (list(range(1, 1001)), 999999999)]
        for values, k in fixed + [(rng.sample(range(1, 1000001), n), rng.randrange(10**9+1)) for n in sizes]:
            split = len(values) - k % len(values)
            yield line([len(values), k]) + line(values), line(values[split:]+values[:split])
    elif kind == "SEAL":
        # Erase adjacent matching pairs to a fixed point, keeping original offsets for remaining closers.
        examples = ["([)]", "([])[]", "(", "]", "(" * 500 + ")" * 500]
        for i, n in enumerate(sizes):
            parts = rng.choices(["()", "[]", "(())", "[()]", "([])", "[[]]"], k=n//5)
            examples.append("".join(parts)+("[(]", "[", "()", ")", "[()])[")[i % 5])
        for text in examples:
            indexed = list(enumerate(text, 1))
            while True:
                removed = set()
                for i, (_, letter) in enumerate(indexed[:-1]):
                    if letter+indexed[i+1][1] in ("()", "[]"):
                        removed.update((i, i+1))
                if not removed:
                    break
                indexed = [pair for i, pair in enumerate(indexed) if i not in removed]
            first = next((i for i, letter in indexed if letter in ")]"), len(text)+1 if indexed else 0)
            yield line([text]), line([first])
    elif kind == "CALL":
        for n, k in [(5, 1), (1, 30), (2, 0), (1000, 30), (1000, 0)] + [(n, rng.randint(1, 30)) for n in sizes]:
            remaining = list(range(1, n+1))
            order, cursor = [], 0
            while remaining:
                order.append(remaining.pop(cursor))
                if remaining:
                    cursor = (cursor+k) % len(remaining)
            yield line([n, k]), line(order)
    elif kind == "WALK":
        samples = [(3, [(1, 2), (3, 2)], [1, 2, 3]), (1, [], [1]), (2, [], [1, 2]), (3, [(1, 2)], [1, 1]),
                   (60, list(permutations(range(1, 61), 2)), [1, 60]*500)]
        for i, length in enumerate(sizes):
            n = rng.randint(4, 60)
            path = [1+j % n for j in range(length)]
            edges = set(zip(path, path[1:]))
            if i % 3:
                pos = rng.randrange(min(n, length-1))
                a, b = path[pos:pos+2]
                edges.remove((a, b))
                edges.add((b, a))
            samples.append((n, sorted(edges), path))
        for n, edges, path in samples:
            pairs = set(edges)
            failure = next((i for i, pair in enumerate(zip(path, path[1:]), 1) if pair not in pairs), 0)
            yield line([n, len(edges)]) + "".join(map(line, edges)) + line([len(path)]) + line(path), line([failure])
    else:
        raise ValueError(kind)
