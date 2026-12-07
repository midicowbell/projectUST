"""Тесты для network.py (только стандартная библиотека).

Запуск из корня репозитория:
    python -m unittest discover -s tests -v
"""

import json
import os
import tempfile
import unittest

from network import load_topology, max_flow, save_topology, validate_topology

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_PATH = os.path.join(HERE, "..", "topology.json")


def two_nodes(capacity):
    """Два узла A -> B с одной связью заданной пропускной способности."""
    return {
        "nodes": [
            {"id": "A", "capacity": 100},
            {"id": "B", "capacity": 100},
        ],
        "links": [{"from": "A", "to": "B", "capacity": capacity}],
    }


class TestMaxFlow(unittest.TestCase):
    def test_simple_two_nodes(self):
        """Простой поток: одна связь ограничивает поток своей ёмкостью."""
        flow, flows, cut = max_flow(two_nodes(7), "A", "B")
        self.assertEqual(flow, 7)
        self.assertEqual(flows[("A", "B")], 7)

    def test_node_capacity_is_bottleneck(self):
        """Узел-посредник с малой пропускной способностью — узкое место."""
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
        flow, flows, cut = max_flow(topology, "A", "C")
        self.assertEqual(flow, 3)
        self.assertEqual(flows[("A", "B")], 3)
        self.assertEqual(flows[("B", "C")], 3)
        self.assertIn({"type": "node", "node": "B", "capacity": 3}, cut)

    def test_link_capacity_is_bottleneck(self):
        """Линия с малой пропускной способностью — узкое место."""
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
        flow, flows, cut = max_flow(topology, "A", "C")
        self.assertEqual(flow, 2)
        self.assertIn(
            {"type": "link", "from": "A", "to": "B", "capacity": 2}, cut
        )

    def test_min_cut_contents(self):
        """Содержимое минимального разреза на графе с двумя путями.

        A--3--B--3--D
        |      |
        4      4
        |      |
        A--4--C--4--D
        Поток: 3 + 4 = 7. Разрез — линии A-B и A-C (3 + 4 = 7).
        """
        topology = {
            "nodes": [
                {"id": "A", "capacity": 100},
                {"id": "B", "capacity": 100},
                {"id": "C", "capacity": 100},
                {"id": "D", "capacity": 100},
            ],
            "links": [
                {"from": "A", "to": "B", "capacity": 3},
                {"from": "A", "to": "C", "capacity": 4},
                {"from": "B", "to": "D", "capacity": 3},
                {"from": "C", "to": "D", "capacity": 4},
            ],
        }
        flow, flows, cut = max_flow(topology, "A", "D")
        self.assertEqual(flow, 7)
        cut_links = {
            (item["from"], item["to"])
            for item in cut
            if item["type"] == "link"
        }
        self.assertEqual(cut_links, {("A", "B"), ("A", "C")})
        self.assertEqual(
            sum(item["capacity"] for item in cut), flow
        )

    def test_sample_topology(self):
        """Пример из topology.json: поток A -> F равен 13.

        Проверка вручную. Верхняя граница: разрез из узла C (4),
        узла D (6) и связи B–E (3) отделяет A от F
        (все пути A–D–F, A–C–F и A–B–E–F проходят через него),
        значит, поток не больше 4 + 6 + 3 = 13.
        А 13 достижимо: A–D–F = 6, A–C–F = 4, A–B–E–F = 3.
        Минимальных разрезов несколько; алгоритм находит этот.
        """
        topology = load_topology(SAMPLE_PATH)
        flow, flows, cut = max_flow(topology, "A", "F")
        self.assertEqual(flow, 13)
        self.assertEqual(
            sum(item["capacity"] for item in cut), flow
        )
        cut_set = {
            (item["type"], item.get("node") or (item["from"], item["to"]))
            for item in cut
        }
        self.assertEqual(
            cut_set,
            {("node", "C"), ("node", "D"), ("link", ("B", "E"))},
        )
        self.assertEqual(flows[("A", "D")], 6)
        self.assertEqual(flows[("C", "F")], 4)

    def test_same_source_and_sink(self):
        """Источник и сток совпадают — ошибка."""
        with self.assertRaises(ValueError):
            max_flow(two_nodes(5), "A", "A")

    def test_unknown_source(self):
        """Неизвестный узел-источник — ошибка."""
        with self.assertRaises(ValueError):
            max_flow(two_nodes(5), "A", "Z")


class TestLoadSaveValidate(unittest.TestCase):
    def test_json_roundtrip(self):
        """Сохранение и загрузка JSON не меняют топологию."""
        topology = load_topology(SAMPLE_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "copy.json")
            save_topology(topology, path)
            with open(path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(saved, topology)
            self.assertEqual(load_topology(path), topology)

    def test_unknown_node_in_link(self):
        """Связь с неизвестным узлом — ошибка проверки."""
        topology = {
            "nodes": [{"id": "A", "capacity": 10}],
            "links": [{"from": "A", "to": "Z", "capacity": 5}],
        }
        with self.assertRaises(ValueError):
            validate_topology(topology)

    def test_negative_capacity(self):
        """Отрицательная пропускная способность — ошибка проверки."""
        topology = {
            "nodes": [
                {"id": "A", "capacity": -1},
                {"id": "B", "capacity": 10},
            ],
            "links": [{"from": "A", "to": "B", "capacity": 5}],
        }
        with self.assertRaises(ValueError):
            validate_topology(topology)

    def test_duplicate_node(self):
        """Два узла с одним id — ошибка проверки."""
        topology = {
            "nodes": [
                {"id": "A", "capacity": 10},
                {"id": "A", "capacity": 5},
            ],
            "links": [],
        }
        with self.assertRaises(ValueError):
            validate_topology(topology)


if __name__ == "__main__":
    unittest.main()
