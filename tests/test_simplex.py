"""Тесты для simplex.py (только стандартная библиотека).

Симплекс-метод сверяется с алгоритмом Эдмондса-Карпа из network.py:
оба метода решают одну и ту же задачу о максимальном потоке,
поэтому величины потока должны совпадать на всех примерах,
включая случайные топологии.

Запуск из корня репозитория:
    python -m unittest discover -s tests -v
"""

import os
import random
import unittest

from network import (
    load_topology,
    max_flow,
    max_flow_edmonds_karp,
    max_flow_simplex,
)

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_PATH = os.path.join(HERE, "..", "topology.json")


def check_flow_valid(test, topology, source, sink, flow_value, flows):
    """Проверить, что потоки допустимы: ёмкости и сохранение потока.

    Для каждого узла считается чистый поток (входящий минус
    исходящий): у источника он равен -flow_value, у стока
    +flow_value, у остальных узлов — нулю.
    """
    caps = {(link["from"], link["to"]): link["capacity"]
            for link in topology["links"]}
    for (u, v), value in flows.items():
        test.assertLessEqual(abs(value), caps[(u, v)] + 1e-6,
                             f"поток по связи {u} — {v} превышает ёмкость")
    net = {node["id"]: 0.0 for node in topology["nodes"]}
    for (u, v), value in flows.items():
        net[u] -= value
        net[v] += value
    for node_id, value in net.items():
        if node_id == source:
            test.assertAlmostEqual(value, -flow_value, places=6)
        elif node_id == sink:
            test.assertAlmostEqual(value, flow_value, places=6)
        else:
            test.assertAlmostEqual(value, 0.0, places=6)


def check_cut_valid(test, flow_value, min_cut):
    """Проверить разрез: сумма ёмкостей его элементов равна потоку."""
    test.assertAlmostEqual(
        sum(item["capacity"] for item in min_cut), flow_value, places=6)


class TestSimplexMatchesEdmondsKarp(unittest.TestCase):
    def test_sample_topology(self):
        """Пример из topology.json: симплекс даёт поток A -> F = 13."""
        topology = load_topology(SAMPLE_PATH)
        flow, flows, cut = max_flow_simplex(topology, "A", "F")
        self.assertEqual(flow, 13)
        check_flow_valid(self, topology, "A", "F", flow, flows)
        check_cut_valid(self, flow, cut)
        cut_set = {
            (item["type"], item.get("node") or (item["from"], item["to"]))
            for item in cut
        }
        self.assertEqual(
            cut_set,
            {("node", "C"), ("node", "D"), ("link", ("B", "E"))},
        )

    def test_two_nodes(self):
        """Два узла: поток равен ёмкости единственной связи."""
        topology = {
            "nodes": [
                {"id": "A", "capacity": 100},
                {"id": "B", "capacity": 100},
            ],
            "links": [{"from": "A", "to": "B", "capacity": 7}],
        }
        flow_s, _, cut_s = max_flow_simplex(topology, "A", "B")
        flow_e, _, _ = max_flow_edmonds_karp(topology, "A", "B")
        self.assertEqual(flow_s, 7)
        self.assertEqual(flow_s, flow_e)
        check_cut_valid(self, flow_s, cut_s)

    def test_node_bottleneck(self):
        """Узел-посредник с малой пропускной способностью."""
        topology = {
            "nodes": [
                {"id": "A", "capacity": 100},
                {"id": "B", "capacity": 3},
                {"id": "C", "capacity": 100},
            ],
            "links": [
                {"from": "A", "to": "B", "capacity": 10},
                {"from": "B", "to": "C", "capacity": 10},
            ],
        }
        flow_s, flows_s, cut_s = max_flow_simplex(topology, "A", "C")
        flow_e, _, _ = max_flow_edmonds_karp(topology, "A", "C")
        self.assertEqual(flow_s, 3)
        self.assertEqual(flow_s, flow_e)
        self.assertIn({"type": "node", "node": "B", "capacity": 3}, cut_s)
        check_flow_valid(self, topology, "A", "C", flow_s, flows_s)

    def test_link_bottleneck(self):
        """Линия с малой пропускной способностью."""
        topology = {
            "nodes": [
                {"id": "A", "capacity": 100},
                {"id": "B", "capacity": 100},
                {"id": "C", "capacity": 100},
            ],
            "links": [
                {"from": "A", "to": "B", "capacity": 2},
                {"from": "B", "to": "C", "capacity": 10},
            ],
        }
        flow_s, _, cut_s = max_flow_simplex(topology, "A", "C")
        flow_e, _, _ = max_flow_edmonds_karp(topology, "A", "C")
        self.assertEqual(flow_s, 2)
        self.assertEqual(flow_s, flow_e)
        self.assertIn(
            {"type": "link", "from": "A", "to": "B", "capacity": 2}, cut_s
        )

    def test_max_flow_uses_simplex(self):
        """max_flow по умолчанию — симплекс-метод, результат тот же."""
        topology = load_topology(SAMPLE_PATH)
        flow, _, cut = max_flow(topology, "A", "F")
        self.assertEqual(flow, 13)
        check_cut_valid(self, flow, cut)

    def test_same_source_and_sink(self):
        """Источник и сток совпадают — ошибка."""
        topology = {
            "nodes": [
                {"id": "A", "capacity": 100},
                {"id": "B", "capacity": 100},
            ],
            "links": [{"from": "A", "to": "B", "capacity": 5}],
        }
        with self.assertRaises(ValueError):
            max_flow_simplex(topology, "A", "A")


def random_topology(rng):
    """Случайная маленькая топология для сверки методов."""
    n = rng.randint(3, 7)
    ids = ["A", "B", "C", "D", "E", "F", "G"][:n]
    nodes = [{"id": node_id, "capacity": rng.randint(0, 10)}
             for node_id in ids]
    links = []
    for i, u in enumerate(ids):
        for v in ids[i + 1:]:
            if rng.random() < 0.4:
                links.append({"from": u, "to": v,
                              "capacity": rng.randint(0, 10)})
    return {"nodes": nodes, "links": links}


class TestSimplexRandomCrossCheck(unittest.TestCase):
    def test_random_topologies(self):
        """Случайная сверка: 100 топологий, симплекс == Эдмондс-Карп.

        Для каждой топологии проверяется: величина потока
        симплекс-метода равна величине потока Эдмондса-Карпа,
        потоки симплекса допустимы (ёмкости и сохранение потока),
        а сумма ёмкостей разреза равна потоку.
        """
        rng = random.Random(20261207)
        for case in range(100):
            topology = random_topology(rng)
            ids = [node["id"] for node in topology["nodes"]]
            source, sink = rng.sample(ids, 2)
            flow_s, flows_s, cut_s = max_flow_simplex(
                topology, source, sink)
            flow_e, _, _ = max_flow_edmonds_karp(topology, source, sink)
            self.assertAlmostEqual(
                flow_s, flow_e, places=6,
                msg=f"случай {case}: симплекс {flow_s} != "
                    f"Эдмондс-Карп {flow_e}, {source} -> {sink}, "
                    f"топология {topology}",
            )
            check_flow_valid(
                self, topology, source, sink, flow_s, flows_s)
            check_cut_valid(self, flow_s, cut_s)


if __name__ == "__main__":
    unittest.main()
