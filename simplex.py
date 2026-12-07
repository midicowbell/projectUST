"""Симплекс-метод для задачи о максимальном потоке.

Здесь решается та же задача, что и в network.py (максимальный поток
между источником и стоком с учётом пропускных способностей линий
и узлов), но другим методом — симплекс-методом для задачи линейного
программирования. Результат сверяется с алгоритмом Эдмондса-Карпа
в network.py: оба метода должны давать одинаковую величину потока.

Формулировка задачи линейного программирования
-----------------------------------------------
Сначала сеть преобразуется так же, как в network.py:
каждый узел v разбивается на два, v_in -> v_out, с пропускной
способностью, равной пропускной способности узла; каждая линия
моделируется двумя направленными рёбрами (в обе стороны).
Поток начинается на выходе источника (_out(source)) и заканчивается
на входе стока (_in(sink)) — поэтому пропускные способности
самих источника и стока не ограничивают поток (как и в network.py).

Переменные:
    x_e >= 0 — поток по каждому направленному ребру e
    разбитого графа.

Целевая функция (максимизировать):
    F = чистый поток, выходящий из _out(source),
      = сумма потоков по рёбрам из _out(source)
        минус поток по ребру source_in -> source_out.

Ограничения:
  1) Сохранение потока в каждой вершине разбитого графа,
     кроме _out(source) и _in(sink):
         сумма входящих потоков = сумма исходящих потоков.
  2) Ограничения пропускной способности каждого ребра:
         0 <= x_e <= cap_e.

Двухфазный симплекс-метод:
  - ограничения приводятся к равенствам (для x_e <= cap_e
    вводится слабая переменная s_e >= 0: x_e + s_e = cap_e);
  - фаза 1: вводится искусственный базис, ищется допустимое
    базисное решение (минимизируется сумма искусственных
    переменных);
  - фаза 2: из допустимого решения ищется оптимум исходной
    целевой функции.
  Чтобы не было зацикливания при вырожденности (а она здесь
  есть: в строках сохранения потока правая часть равна нулю),
  выбор вводимой и выводимой переменных идёт по правилу Бланда:
  вводится переменная с наименьшим номером среди подходящих,
  а при равных отношениях выводится та, у которой базисная
  переменная имеет наименьший номер.

Минимальный разрез (узкое место) находится так же, как
в network.py: по остаточному графу симплексного потока
(рёбра с остаточной пропускной способностью) ищутся вершины,
достижимые из выхода источника; рёбра из достижимой области
в недостижимую и образуют разрез.

Используется только стандартная библиотека Python.
"""

from collections import deque

EPS = 1e-9          # допуск для сравнения чисел с нулём
MAX_ITERATIONS = 10000


# ---------------------------------------------------------------------------
# Разбитый граф (как в network.py, плюс фиктивные источник и сток)
# ---------------------------------------------------------------------------

def _in(node_id):
    """Имя входной половины узла после разбиения."""
    return f"{node_id}:in"


def _out(node_id):
    """Имя выходной половины узла после разбиения."""
    return f"{node_id}:out"


def _build_split_edges(topology):
    """Построить список направленных рёбер разбитого графа.

    Возвращает список кортежей (u, v, capacity, kind, ref):
      kind == "node": ref — id узла (ребро v_in -> v_out);
      kind == "link": ref — (from, to) исходной связи.
    """
    edges = []
    for node in topology["nodes"]:
        edges.append((_in(node["id"]), _out(node["id"]),
                      node["capacity"], "node", node["id"]))
    for link in topology["links"]:
        u, v, cap = link["from"], link["to"], link["capacity"]
        edges.append((_out(u), _in(v), cap, "link", (u, v)))
        edges.append((_out(v), _in(u), cap, "link", (v, u)))
    return edges


# ---------------------------------------------------------------------------
# Двухфазный симплекс-метод
# ---------------------------------------------------------------------------

def _pivot(A, b, basis, row, col):
    """Один шаг жорданова исключения: ввести переменную col в базис.

    A — матрица ограничений, b — правые части, basis — базисные
    переменные по строкам. После вызова basis[row] == col.
    """
    piv = A[row][col]
    A[row] = [value / piv for value in A[row]]
    b[row] /= piv
    for i in range(len(A)):
        if i != row and A[i][col] != 0.0:
            factor = A[i][col]
            A[i] = [a - factor * p for a, p in zip(A[i], A[row])]
            b[i] -= factor * b[row]
            if -EPS < b[i] < 0:
                b[i] = 0.0
    basis[row] = col


def _run_simplex(A, b, basis, c):
    """Итерации симплекс-метода с правилом Бланда.

    Максимизирует c^T x при A x = b, x >= 0. На входе basis —
    допустимый базис (все b[i] >= 0). На выходе A, b, basis
    приведены к оптимальному базису.
    """
    rows = len(A)
    cols = len(c)
    for _ in range(MAX_ITERATIONS):
        basis_set = set(basis)
        entering = None
        for j in range(cols):
            if j in basis_set:
                continue
            # Приведённая цена: c_j - сумма c[basis_i] * A[i][j].
            reduced = c[j]
            for i in range(rows):
                if c[basis[i]] != 0.0 and A[i][j] != 0.0:
                    reduced -= c[basis[i]] * A[i][j]
            if reduced > EPS:
                entering = j  # правило Бланда: наименьший номер
                break
        if entering is None:
            return  # оптимум достигнут

        leaving = None
        best_ratio = None
        best_basis = None
        for i in range(rows):
            if A[i][entering] > EPS:
                ratio = b[i] / A[i][entering]
                if (best_ratio is None
                        or ratio < best_ratio - EPS
                        or (abs(ratio - best_ratio) <= EPS
                            and basis[i] < best_basis)):
                    leaving = i
                    best_ratio = ratio
                    best_basis = basis[i]
        if leaving is None:
            raise ValueError("Целевая функция не ограничена сверху")
        _pivot(A, b, basis, leaving, entering)
    raise RuntimeError("Симплекс-метод не сошёлся (превышено число итераций)")


def _solution(basis, b, total_vars):
    """Значения переменных по текущему базису."""
    x = [0.0] * total_vars
    for i, var in enumerate(basis):
        x[var] = b[i]
    return x


def _simplex_maximize(c, A, b):
    """Максимизировать c^T x при A x = b, x >= 0 (двухфазный метод).

    Возвращает (значение, x). Исходные c, A, b не меняются.
    """
    rows = len(A)
    n_vars = len(c)
    # Копия системы + искусственные переменные (единичная матрица).
    A = [list(map(float, row)) + [0.0] * rows for row in A]
    for i in range(rows):
        A[i][n_vars + i] = 1.0
    b = [float(value) for value in b]
    for i in range(rows):
        if b[i] < 0:
            A[i] = [-value for value in A[i]]
            b[i] = -b[i]
    total = n_vars + rows
    basis = [n_vars + i for i in range(rows)]

    # ---- Фаза 1: найти допустимое базисное решение. ----
    # Максимизируем -(сумма искусственных переменных).
    c1 = [0.0] * total
    for i in range(rows):
        c1[n_vars + i] = -1.0
    _run_simplex(A, b, basis, c1)
    x = _solution(basis, b, total)
    if sum(x[n_vars + i] for i in range(rows)) > 1e-6:
        raise ValueError("Система ограничений несовместна")

    # ---- Вывести искусственные переменные из базиса. ----
    redundant = []
    for i in range(rows):
        if basis[i] >= n_vars:
            # Ищем неискусственную переменную с ненулевым
            # коэффициентом в этой строке и вводим её в базис.
            j = next((j for j in range(n_vars) if abs(A[i][j]) > EPS),
                     None)
            if j is not None:
                _pivot(A, b, basis, i, j)
            else:
                redundant.append(i)  # строка избыточна
    keep = [i for i in range(rows) if i not in redundant]
    A = [[A[i][j] for j in range(n_vars)] for i in keep]
    b = [b[i] for i in keep]
    basis = [basis[i] for i in keep]

    # ---- Фаза 2: оптимум исходной целевой функции. ----
    _run_simplex(A, b, basis, list(c))
    x = _solution(basis, b, n_vars)
    value = sum(c[j] * x[j] for j in range(n_vars))
    return value, x


# ---------------------------------------------------------------------------
# Максимальный поток симплекс-методом
# ---------------------------------------------------------------------------

def _snap(value):
    """Убрать шум вычислений с плавающей точкой: 12.999999999 -> 13."""
    if abs(value - round(value)) < 1e-6:
        return float(round(value))
    return value


def solve_max_flow(topology, source, sink):
    """Найти максимальный поток от source к sink симплекс-методом.

    Возвращает (flow_value, flows, min_cut) — в том же виде,
    что и network.max_flow:
      flow_value — величина максимального потока;
      flows — словарь {(u, v): поток} для каждой связи;
      min_cut — список узких мест (словари "node"/"link"),
              сумма пропускных способностей которых равна потоку.
    """
    if source == sink:
        raise ValueError("Источник и сток должны быть разными узлами")

    edges = _build_split_edges(topology)
    m = len(edges)
    n_vars = 2 * m  # потоки x_e и слабые переменные s_e

    # Вершины разбитого графа, кроме выхода источника и входа
    # стока: для них записывается сохранение потока.
    start = _out(source)
    end = _in(sink)
    vertices = []
    for node in topology["nodes"]:
        for vertex in (_in(node["id"]), _out(node["id"])):
            if vertex not in (start, end):
                vertices.append(vertex)

    rows = len(vertices) + m
    A = [[0.0] * n_vars for _ in range(rows)]
    b = [0.0] * rows
    for i, vertex in enumerate(vertices):
        for j, (u, v, cap, kind, ref) in enumerate(edges):
            if v == vertex:
                A[i][j] += 1.0  # поток входит в вершину
            if u == vertex:
                A[i][j] -= 1.0  # поток выходит из вершины
    for j, (u, v, cap, kind, ref) in enumerate(edges):
        row = len(vertices) + j
        A[row][j] = 1.0        # x_e ...
        A[row][m + j] = 1.0    # ... + s_e = cap_e
        b[row] = float(cap)

    # Целевая функция: чистый поток, выходящий из _out(source):
    # +1 для рёбер из start, -1 для рёбер в start.
    c = [0.0] * n_vars
    for j, (u, v, cap, kind, ref) in enumerate(edges):
        if u == start:
            c[j] += 1.0
        if v == start:
            c[j] -= 1.0
    value, x = _simplex_maximize(c, A, b)
    x = [_snap(item) if abs(item) > EPS else 0.0 for item in x]

    flow_value = _snap(value)

    # Потоки по связям топологии.
    index = {}
    for j, (u, v, cap, kind, ref) in enumerate(edges):
        index[(u, v)] = j
    flows = {}
    for link in topology["links"]:
        u, v, cap = link["from"], link["to"], link["capacity"]
        forward = x[index[(_out(u), _in(v))]]
        backward = x[index[(_out(v), _in(u))]]
        flows[(u, v)] = _snap(forward - backward)

    # Остаточный граф и минимальный разрез (как в network.py).
    residual = {}
    for j, (u, v, cap, kind, ref) in enumerate(edges):
        residual.setdefault(u, {})
        residual.setdefault(v, {})
        residual[u][v] = residual[u].get(v, 0.0) + (cap - x[j])
        residual[v][u] = residual[v].get(u, 0.0) + x[j]
    reachable = {start}
    queue = deque([start])
    while queue:
        u = queue.popleft()
        for v, capacity in residual.get(u, {}).items():
            if capacity > EPS and v not in reachable:
                reachable.add(v)
                queue.append(v)
    min_cut = []
    seen_links = set()
    for (u, v, cap, kind, ref) in edges:
        if cap <= 0:
            continue
        if u in reachable and v not in reachable:
            if kind == "node":
                min_cut.append({"type": "node", "node": ref,
                                "capacity": cap})
            else:
                pair = frozenset(ref)
                if pair in seen_links:
                    continue
                seen_links.add(pair)
                min_cut.append({"type": "link", "from": ref[0],
                                "to": ref[1], "capacity": cap})
    return flow_value, flows, min_cut
