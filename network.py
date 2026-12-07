"""Модель сети и алгоритмы оценки пропускной способности.

Здесь только математика, без интерфейса: загрузка топологии из JSON,
проверка данных и расчёт максимального потока.

Основной метод расчёта — симплекс-метод для задачи линейного
программирования (см. simplex.py). Алгоритм Эдмондса-Карпа
(max_flow_edmonds_karp) сохранён как независимая сверка:
оба метода должны давать одинаковую величину потока.

Идея расчёта:
- каждая линия (связь) имеет пропускную способность;
- каждый узел тоже имеет пропускную способность;
- чтобы учесть узлы, каждый узел v разбивается на два: v_in -> v_out
  с пропускной способностью, равной пропускной способности узла;
- линии считаются ненаправленными: поток может идти в любую сторону,
  поэтому линия моделируется двумя направленными рёбрами;
- максимальный поток ищется от источника к стоку;
- узкое место — это минимальный разрез: набор рёбер (линий и/или узлов),
  суммарная пропускная способность которых равна максимальному потоку.
"""

import json
from collections import deque

from simplex import solve_max_flow as _simplex_solve


# ---------------------------------------------------------------------------
# Загрузка и сохранение топологии
# ---------------------------------------------------------------------------

def load_topology(path):
    """Загрузить топологию из JSON-файла и проверить её.

    Формат файла:
        {
          "nodes": [{"id": "A", "capacity": 100, "x": 0.3, "y": 0.15}, ...],
          "links": [{"from": "A", "to": "B", "capacity": 6}, ...]
        }

    Координаты x, y (от 0 до 1) нужны только для рисования графа.
    """
    with open(path, "r", encoding="utf-8") as f:
        topology = json.load(f)
    validate_topology(topology)
    return topology


def save_topology(topology, path):
    """Проверить топологию и сохранить её в JSON-файл."""
    validate_topology(topology)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(topology, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Проверка топологии
# ---------------------------------------------------------------------------

def _check_capacity(value, what):
    """Проверить, что пропускная способность — неотрицательное число."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{what}: пропускная способность должна быть числом")
    if value < 0:
        raise ValueError(f"{what}: пропускная способность не может быть отрицательной")


def validate_topology(topology):
    """Проверить топологию, при ошибке — ValueError с понятным текстом."""
    if not isinstance(topology, dict):
        raise ValueError("Топология должна быть объектом с ключами 'nodes' и 'links'")
    nodes = topology.get("nodes")
    links = topology.get("links")
    if not isinstance(nodes, list) or not isinstance(links, list):
        raise ValueError("Топология должна содержать списки 'nodes' и 'links'")
    if not nodes:
        raise ValueError("В топологии нет ни одного узла")

    ids = set()
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("Каждый узел должен быть объектом")
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id:
            raise ValueError("У каждого узла должен быть непустой строковый id")
        if node_id in ids:
            raise ValueError(f"Узел {node_id!r} встречается дважды")
        ids.add(node_id)
        if "capacity" not in node:
            raise ValueError(f"У узла {node_id!r} нет пропускной способности")
        _check_capacity(node["capacity"], f"Узел {node_id!r}")
        for coord in ("x", "y"):
            if coord in node:
                value = node[coord]
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    raise ValueError(f"Узел {node_id!r}: координата {coord} должна быть числом")
                if not 0 <= value <= 1:
                    raise ValueError(f"Узел {node_id!r}: координата {coord} должна быть от 0 до 1")

    seen_links = set()
    for link in links:
        if not isinstance(link, dict):
            raise ValueError("Каждая связь должна быть объектом")
        u = link.get("from")
        v = link.get("to")
        if u not in ids:
            raise ValueError(f"Связь ссылается на неизвестный узел {u!r}")
        if v not in ids:
            raise ValueError(f"Связь ссылается на неизвестный узел {v!r}")
        if u == v:
            raise ValueError(f"Связь {u!r} — {v!r}: узел не может быть связан сам с собой")
        pair = frozenset((u, v))
        if pair in seen_links:
            raise ValueError(f"Связь {u!r} — {v!r} встречается дважды")
        seen_links.add(pair)
        if "capacity" not in link:
            raise ValueError(f"У связи {u!r} — {v!r} нет пропускной способности")
        _check_capacity(link["capacity"], f"Связь {u!r} — {v!r}")


# ---------------------------------------------------------------------------
# Построение сети для алгоритма максимального потока
# ---------------------------------------------------------------------------

def _in(node_id):
    """Имя входной половины узла после разбиения."""
    return f"{node_id}:in"


def _out(node_id):
    """Имя выходной половины узла после разбиения."""
    return f"{node_id}:out"


def _add_edge(graph, u, v, capacity):
    """Добавить направленное ребро (и обратное ребро с нулевой ёмкостью)."""
    graph.setdefault(u, {})
    graph.setdefault(v, {})
    graph[u][v] = graph[u].get(v, 0) + capacity
    graph[u].setdefault(v, graph[u][v])
    if u not in graph[v]:
        graph[v][u] = 0


def _build_flow_network(topology):
    """Построить сеть с разбиением узлов.

    Возвращает (graph, split_edges), где graph — остаточная сеть
    (словарь словарей), а split_edges — список исходных рёбер вида
    (u, v, capacity, kind, ref):
      kind == "node": ref — id узла;
      kind == "link": ref — (from, to) исходной связи.
    """
    graph = {}
    split_edges = []
    for node in topology["nodes"]:
        u, v = _in(node["id"]), _out(node["id"])
        _add_edge(graph, u, v, node["capacity"])
        split_edges.append((u, v, node["capacity"], "node", node["id"]))
    for link in topology["links"]:
        u, v, cap = link["from"], link["to"], link["capacity"]
        # Линия ненаправленная: поток может идти в обе стороны.
        _add_edge(graph, _out(u), _in(v), cap)
        _add_edge(graph, _out(v), _in(u), cap)
        split_edges.append((_out(u), _in(v), cap, "link", (u, v)))
        split_edges.append((_out(v), _in(u), cap, "link", (v, u)))
    return graph, split_edges


def _bfs(graph, source, sink):
    """Поиск в ширину: найти кратчайший путь с остаточной ёмкостью.

    Возвращает словарь родителей или None, если пути нет.
    """
    parent = {source: None}
    queue = deque([source])
    while queue:
        u = queue.popleft()
        for v, capacity in graph.get(u, {}).items():
            if capacity > 0 and v not in parent:
                parent[v] = u
                if v == sink:
                    return parent
                queue.append(v)
    return None


def _reachable(graph, source):
    """Множество вершин, достижимых из source по остаточным рёбрам."""
    seen = {source}
    queue = deque([source])
    while queue:
        u = queue.popleft()
        for v, capacity in graph.get(u, {}).items():
            if capacity > 0 and v not in seen:
                seen.add(v)
                queue.append(v)
    return seen


# ---------------------------------------------------------------------------
# Максимальный поток и минимальный разрез
# ---------------------------------------------------------------------------

def _validate_endpoints(topology, source, sink):
    """Проверить источник и сток: разные узлы, оба есть в топологии."""
    if source == sink:
        raise ValueError("Источник и сток должны быть разными узлами")
    ids = {node["id"] for node in topology["nodes"]}
    if source not in ids:
        raise ValueError(f"Неизвестный узел-источник {source!r}")
    if sink not in ids:
        raise ValueError(f"Неизвестный узел-сток {sink!r}")


def max_flow_simplex(topology, source, sink):
    """Найти максимальный поток от source к sink симплекс-методом.

    Основной метод расчёта (см. simplex.py). Возвращает
    (flow_value, flows, min_cut) — в том же виде, что и max_flow.
    """
    validate_topology(topology)
    _validate_endpoints(topology, source, sink)
    return _simplex_solve(topology, source, sink)


def max_flow(topology, source, sink):
    """Найти максимальный поток от source к sink.

    Основной метод — симплекс-метод (max_flow_simplex).
    Алгоритм Эдмондса-Карпа доступен как max_flow_edmonds_karp
    для независимой сверки результата.

    Возвращает (flow_value, flows, min_cut):
      flow_value — величина максимального потока;
      flows — словарь {(u, v): поток} для каждой связи из топологии
              (положительное значение — поток идёт от u к v,
               отрицательное — наоборот);
      min_cut — список узких мест, каждое — словарь:
              {"type": "node", "node": id, "capacity": c} — узел,
              {"type": "link", "from": u, "to": v, "capacity": c} — линия.
              Сумма пропускных способностей элементов разреза
              равна величине максимального потока.
    """
    return max_flow_simplex(topology, source, sink)


def max_flow_edmonds_karp(topology, source, sink):
    """Найти максимальный поток алгоритмом Эдмондса-Карпа.

    Независимая сверка для симплекс-метода: оба метода должны
    давать одинаковую величину потока. Возвращает то же,
    что и max_flow.
    """
    validate_topology(topology)
    _validate_endpoints(topology, source, sink)

    graph, split_edges = _build_flow_network(topology)
    start = _out(source)  # поток начинается на выходе источника
    end = _in(sink)       # и заканчивается на входе стока

    # Алгоритм Эдмондса-Карпа: пока есть путь, толкаем по нему
    # максимально возможный поток.
    flow_value = 0
    while True:
        parent = _bfs(graph, start, end)
        if parent is None or end not in parent:
            break
        # Наименьшая остаточная ёмкость на найденном пути.
        bottleneck = float("inf")
        v = end
        while parent[v] is not None:
            u = parent[v]
            bottleneck = min(bottleneck, graph[u][v])
            v = u
        # Проталкиваем поток и обновляем остаточную сеть.
        v = end
        while parent[v] is not None:
            u = parent[v]
            graph[u][v] -= bottleneck
            graph[v][u] = graph[v].get(u, 0) + bottleneck
            v = u
        flow_value += bottleneck

    # Потоки по связям: сколько прошло в каждую сторону.
    flows = {}
    for link in topology["links"]:
        u, v, cap = link["from"], link["to"], link["capacity"]
        forward = cap - graph[_out(u)][_in(v)]   # поток u -> v
        backward = cap - graph[_out(v)][_in(u)]  # поток v -> u
        flows[(u, v)] = forward - backward

    # Минимальный разрез: рёбра из достижимой области в недостижимую.
    reachable = _reachable(graph, start)
    min_cut = []
    seen_links = set()
    for u, v, cap, kind, ref in split_edges:
        if cap <= 0 or u not in reachable or v in reachable:
            continue
        if kind == "node":
            min_cut.append({"type": "node", "node": ref, "capacity": cap})
        else:
            pair = frozenset(ref)
            if pair in seen_links:
                continue
            seen_links.add(pair)
            min_cut.append(
                {"type": "link", "from": ref[0], "to": ref[1], "capacity": cap}
            )
    return flow_value, flows, min_cut
