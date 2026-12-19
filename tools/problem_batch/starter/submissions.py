"""Instructor-only Python submissions. None is copied to the OJ image, public materials or import ZIP."""
UNDIRECTED = """n, m = map(int, input().split())
g = [[] for _ in range(n+1)]
for _ in range(m):
    a, b = map(int, input().split())
    g[a].append(b)
    g[b].append(a)
"""
DIRECTED = UNDIRECTED.replace("    g[b].append(a)\n", "")
DISTANCE = """dist = [-1]*(n+1)
for v in queue:
    dist[v] = 0
for v in queue:
    for w in g[v]:
        if dist[w] < 0:
            dist[w] = dist[v]+1
            queue.append(w)
"""
GRID = """h, w = map(int, input().split())
a = [list(input()) for _ in range(h)]
directions = [(1,0), (0,1), (-1,0), (0,-1)]
"""
PROGRAMS = {
    "BFS": UNDIRECTED + "queue = [1]\n" + DISTANCE + "print(dist[n])\n",
    "DFS": UNDIRECTED + """seen = set()
def visit(u):
    seen.add(u)
    for v in g[u]:
        if v not in seen:
            visit(v)
count = 0
for v in range(1,n+1):
    if v not in seen:
        visit(v)
        count += 1
print(count)
""",
    "LIGHTS": """n, k = map(int, input().split())
was_on = False
count = 0
for x in map(int,input().split()):
    on = x >= k
    if on and not was_on:
        count += 1
    was_on = on
print(count)
""",
    "RALLY": """n = int(input())
best = length = 0
for x in map(int,input().split()):
    length = length+1 if x else 0
    best = max(best, length)
print(best)
""",
    "PREFIX": """n, q = map(int, input().split())
p = [0]
for x in map(int,input().split()):
    p.append(p[-1]+x)
for _ in range(q):
    l,r = map(int,input().split())
    print(p[r]-p[l-1])
""",
    "PAINT": """n, q = map(int, input().split())
change = [0]*(n+2)
for _ in range(q):
    l,r = map(int,input().split())
    change[l] += 1
    change[r+1] -= 1
answer = depth = 0
for i in range(1, n+1):
    depth += change[i]
    if depth >= 2:
        answer += 1
print(answer)
""",
    "UNDO": """n = int(input())
cards = []
for value in map(int,input().split()):
    if value:
        cards.append(value)
    elif cards:
        cards.pop()
print(sum(cards))
""",
    "CANCEL": """stack = []
for bead in input().strip():
    if stack and stack[-1] == bead:
        stack.pop()
    else:
        stack.append(bead)
print(''.join(stack) or '-')
""",
    "FERRY": """from collections import deque
n = int(input())
q = deque()
for event in map(int,input().split()):
    if event > 0:
        q.append(event)
    else:
        for _ in range(min(len(q),-event)):
            q.popleft()
print(*(q or [0]))
""",
    "WINDOW": """from collections import deque
n, w = map(int, input().split())
q = deque()
best = 0
for t in map(int, input().split()):
    q.append(t)
    while q and q[0] < t-w:
        q.popleft()
    best = max(best, len(q))
print(best)
""",
    "DEGREE": UNDIRECTED + "print(*(len(g[i]) for i in range(1,n+1)))\n",
    "MUTUAL": """n, m = map(int, input().split())
pairs = set()
total = 0
for _ in range(m):
    a, b = map(int, input().split())
    if (b,a) in pairs:
        total += 1
    pairs.add((a,b))
print(total)
""",
    "GRID": GRID + """dist = [[-1]*w for _ in range(h)]
dist[0][0] = 0
q = [(0,0)]
for r,c in q:
    for dr,dc in directions:
        i,j = r+dr,c+dc
        if 0 <= i < h and 0 <= j < w and a[i][j] == '.' and dist[i][j] < 0:
            dist[i][j] = dist[r][c] + 1
            q.append((i,j))
print(dist[-1][-1])
""",
    "BEACON": UNDIRECTED + "queue = list(map(int,input().split()))[1:]\n" + DISTANCE + "print(-1 if -1 in dist[1:] else max(dist))\n",
    "RING": UNDIRECTED + "k = int(input())\nqueue = [1]\n" + DISTANCE + "print(dist[1:].count(k))\n",
    "COUNT": UNDIRECTED + """dist = [-1]*(n+1)
ways = [0]*(n+1)
dist[1], ways[1] = 0, 1
q = [1]
for u in q:
    for v in g[u]:
        if dist[v] < 0:
            dist[v] = dist[u]+1
            q.append(v)
        if dist[v] == dist[u]+1:
            ways[v] = (ways[v]+ways[u]) % 1000000007
print(ways[n])
""",
    "ISLAND": GRID + """def area(r,c):
    a[r][c] = '0'
    size = 1
    for dr,dc in directions:
        i,j = r+dr,c+dc
        if 0 <= i < h and 0 <= j < w and a[i][j] == '1':
            size += area(i,j)
    return size
answer = 0
for i in range(h):
    for j in range(w):
        if a[i][j] == '1':
            answer = max(answer, area(i,j))
print(answer)
""",
    "CYCLE": DIRECTED + """color = [0]*(n+1)
def loop(u):
    color[u] = 1
    for v in g[u]:
        if color[v] == 1 or (color[v] == 0 and loop(v)):
            return True
    color[u] = 2
    return False
print('YES' if any(color[v] == 0 and loop(v) for v in range(1,n+1)) else 'NO')
""",
    "TREE": """n = int(input())
children = [[] for _ in range(n+1)]
if n > 1:
    for idx, parent in enumerate(map(int,input().split()), 2):
        children[parent].append(idx)
size = [0]*(n+1)
def visit(u):
    size[u] = sum(visit(v) for v in children[u])
    return size[u]+1
visit(1)
print(*size[1:])
""",
    "TRAIL": UNDIRECTED + """seen = set()
def count(u):
    if u == n:
        return 1
    seen.add(u)
    total = sum(count(v) for v in g[u] if v not in seen)
    seen.remove(u)
    return total
print(count(1))
""",
}

# A specific plausible mistake for each program. Verify the outcome is WA, never a crash.
MISTAKES = {
    "BFS": ("print(dist[n])", "print(max(0,dist[n]))"),
    "DFS": ("if v not in seen:\n        visit", "if v not in seen and g[v]:\n        visit"),
    "LIGHTS": ("x >= k", "x > k"),
    "RALLY": ("else 0", "else length"),
    "PREFIX": ("p[l-1]", "p[l]"),
    "PAINT": ("change[r+1]", "change[r]"),
    "UNDO": ("cards.pop()", "cards.pop(0)"),
    "CANCEL": ("stack[-1]", "stack[0]"),
    "FERRY": ("q.popleft()", "q.pop()"),
    "WINDOW": ("q[0] < t-w", "q[0] <= t-w"),
    "DEGREE": ("    g[b].append(a)", ""),
    "MUTUAL": ("(b,a) in pairs", "(a,b) in pairs"),
    "GRID": ("dist[0][0] = 0", "dist[0][0] = 1"),
    "BEACON": ("[1:]\ndist =", "[1:2]\ndist ="),
    "RING": ("dist[1:].count(k)", "sum(0 <= d <= k for d in dist[1:])"),
    "COUNT": ("(ways[v]+ways[u])", "ways[u]"),
    "ISLAND": ("(0,-1)]", "(0,-1), (1,1), (-1,-1)]"),
    "CYCLE": ("color[v] == 1", "color[v] != 0"),
    "TREE": ("print(*size[1:])", "print(*(x+1 for x in size[1:]))"),
    "TRAIL": ("    seen.remove(u)", ""),
}


SUPPLEMENT = {
    "COOL": """n = int(input())
temps = list(map(int, input().split()))
best = when = 0
for i in range(1, n):
    gap = temps[i-1]-temps[i]
    if gap > best:
        best = gap
        when = i+1
print(best, when)
""",
    "SEATS": """n, k = map(int, input().split())
badges = list(map(int, input().split()))
seats = [0] * n
for i, badge in enumerate(badges):
    seats[(i+k) % n] = badge
print(*seats)
""",
    "SEAL": """text = input()
stack = []
match = {')':'(', ']':'['}
for i, ch in enumerate(text, 1):
    if ch not in match:
        stack.append(ch)
    elif not stack or stack[-1] != match[ch]:
        print(i)
        break
    else:
        stack.pop()
else:
    print(len(text)+1 if stack else 0)
""",
    "CALL": """from collections import deque
n, k = map(int, input().split())
queue = deque(range(1, n+1))
out = []
while queue:
    out.append(queue.popleft())
    queue.rotate(-k)
print(*out)
""",
    "WALK": """n, m = map(int, input().split())
edges = [set() for _ in range(n+1)]
for _ in range(m):
    a, b = map(int, input().split())
    edges[a].add(b)
k = int(input())
path = list(map(int, input().split()))
for i in range(1, k):
    if path[i] not in edges[path[i-1]]:
        print(i)
        break
else:
    print(0)
"""
}
MISTAKES.update({"COOL": ("gap > best", "gap >= best"), "SEATS": ("(i+k)", "(i-k)"), "SEAL": (" or stack[-1] != match[ch]", ""),
                 "CALL": ("rotate(-k)", "rotate(k)"), "WALK": ("edges[a].add(b)", "edges[a].add(b); edges[b].add(a)")})


def wrong(code):
    program = (SUPPLEMENT if code in SUPPLEMENT else PROGRAMS)[code]
    old, new = MISTAKES[code]
    if program.count(old) != 1:
        raise ValueError(code)
    return program.replace(old, new)
