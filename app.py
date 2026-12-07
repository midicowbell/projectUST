"""Графический интерфейс приложения (Tkinter, только стандартная библиотека).

Запуск:
    python app.py

Окно показывает граф сети: узлы — кружки с именем и пропускной
способностью, связи — линии с подписями пропускной способности.
Можно загружать и сохранять топологию в JSON, добавлять и удалять
узлы и связи, менять пропускные способности, выбирать источник
и сток, считать максимальный поток и видеть узкое место.

Расчёт выполняется симплекс-методом (задача линейного
программирования, см. simplex.py); результат сверяется
с алгоритмом Эдмондса-Карпа из network.py.
"""

import json
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from network import load_topology, max_flow, save_topology, validate_topology

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FILE = os.path.join(APP_DIR, "topology.json")

NODE_RADIUS = 26
CANVAS_WIDTH = 640
CANVAS_HEIGHT = 560


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Оценка пропускной способности сети — Задание 5")
        self.geometry("1020x620")

        self.topology = {"nodes": [], "links": []}
        self.selected = None  # ("node", id) или ("link", (u, v))
        self.dragging = None  # id перетаскиваемого узла
        self.last_result = None  # (flow, flows, min_cut) после расчёта

        self._build_widgets()
        self._load_default()

    # ------------------------------------------------------------------
    # Построение интерфейса
    # ------------------------------------------------------------------
    def _build_widgets(self):
        main = ttk.Frame(self)
        main.pack(fill=tk.BOTH, expand=True)

        # Слева — холст с графом.
        self.canvas = tk.Canvas(main, width=CANVAS_WIDTH, height=CANVAS_HEIGHT,
                                bg="white", highlightthickness=1,
                                highlightbackground="#999999")
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Configure>", lambda event: self._draw())

        # Справа — панель управления.
        panel = ttk.Frame(main, padding=8)
        panel.pack(side=tk.RIGHT, fill=tk.Y)

        ttk.Label(panel, text="Топология", font=("", 11, "bold")).pack(anchor=tk.W)
        row = ttk.Frame(panel)
        row.pack(fill=tk.X, pady=2)
        ttk.Button(row, text="Загрузить JSON", command=self._on_load).pack(
            side=tk.LEFT, padx=2)
        ttk.Button(row, text="Сохранить JSON", command=self._on_save).pack(
            side=tk.LEFT, padx=2)

        ttk.Separator(panel).pack(fill=tk.X, pady=8)
        ttk.Label(panel, text="Расчёт", font=("", 11, "bold")).pack(anchor=tk.W)
        ttk.Label(panel, text="Источник:").pack(anchor=tk.W)
        self.source_var = tk.StringVar()
        self.source_box = ttk.Combobox(panel, textvariable=self.source_var,
                                       state="readonly", width=12)
        self.source_box.pack(anchor=tk.W, pady=2)
        ttk.Label(panel, text="Сток:").pack(anchor=tk.W)
        self.sink_var = tk.StringVar()
        self.sink_box = ttk.Combobox(panel, textvariable=self.sink_var,
                                     state="readonly", width=12)
        self.sink_box.pack(anchor=tk.W, pady=2)
        ttk.Button(panel, text="Рассчитать", command=self._on_calculate).pack(
            fill=tk.X, pady=6)

        ttk.Separator(panel).pack(fill=tk.X, pady=8)
        ttk.Label(panel, text="Выбранный элемент", font=("", 11, "bold")).pack(
            anchor=tk.W)
        self.selected_label = ttk.Label(panel, text="ничего не выбрано")
        self.selected_label.pack(anchor=tk.W)
        ttk.Label(panel, text="Пропускная способность:").pack(anchor=tk.W)
        self.capacity_var = tk.StringVar()
        ttk.Entry(panel, textvariable=self.capacity_var, width=14).pack(
            anchor=tk.W, pady=2)
        ttk.Button(panel, text="Применить", command=self._on_apply_capacity).pack(
            fill=tk.X, pady=2)
        ttk.Button(panel, text="Удалить выбранное",
                   command=self._on_delete).pack(fill=tk.X, pady=2)

        ttk.Separator(panel).pack(fill=tk.X, pady=8)
        ttk.Label(panel, text="Новый узел", font=("", 11, "bold")).pack(anchor=tk.W)
        ttk.Button(panel, text="Добавить узел", command=self._on_add_node).pack(
            fill=tk.X, pady=2)

        ttk.Separator(panel).pack(fill=tk.X, pady=8)
        ttk.Label(panel, text="Новая связь", font=("", 11, "bold")).pack(anchor=tk.W)
        link_row = ttk.Frame(panel)
        link_row.pack(fill=tk.X, pady=2)
        self.new_from_var = tk.StringVar()
        self.new_to_var = tk.StringVar()
        self.new_from_box = ttk.Combobox(link_row, textvariable=self.new_from_var,
                                         state="readonly", width=6)
        self.new_from_box.pack(side=tk.LEFT, padx=2)
        ttk.Label(link_row, text="—").pack(side=tk.LEFT)
        self.new_to_box = ttk.Combobox(link_row, textvariable=self.new_to_var,
                                       state="readonly", width=6)
        self.new_to_box.pack(side=tk.LEFT, padx=2)
        self.new_cap_var = tk.StringVar(value="5")
        ttk.Entry(panel, textvariable=self.new_cap_var, width=14).pack(
            anchor=tk.W, pady=2)
        ttk.Button(panel, text="Добавить связь", command=self._on_add_link).pack(
            fill=tk.X, pady=2)

        ttk.Separator(panel).pack(fill=tk.X, pady=8)
        ttk.Label(panel, text="Результат", font=("", 11, "bold")).pack(anchor=tk.W)
        self.result_text = tk.Text(panel, width=34, height=12, wrap=tk.WORD)
        self.result_text.pack(fill=tk.BOTH, expand=True)
        self.result_text.configure(state=tk.DISABLED)

    # ------------------------------------------------------------------
    # Загрузка топологии по умолчанию
    # ------------------------------------------------------------------
    def _load_default(self):
        if os.path.exists(DEFAULT_FILE):
            try:
                self.topology = load_topology(DEFAULT_FILE)
            except (OSError, ValueError) as e:
                messagebox.showerror("Ошибка", f"Не удалось загрузить {DEFAULT_FILE}:\n{e}")
                self.topology = {"nodes": [], "links": []}
        self._refresh_node_lists()
        self._draw()

    def _refresh_node_lists(self):
        ids = [node["id"] for node in self.topology["nodes"]]
        for box in (self.source_box, self.sink_box,
                    self.new_from_box, self.new_to_box):
            box["values"] = ids
        # Значения по умолчанию: первый узел — источник, последний — сток.
        if self.source_var.get() not in ids:
            self.source_var.set(ids[0] if ids else "")
        if self.sink_var.get() not in ids:
            self.sink_var.set(ids[-1] if ids else "")
        if self.new_from_var.get() not in ids:
            self.new_from_var.set(ids[0] if ids else "")
        if self.new_to_var.get() not in ids:
            self.new_to_var.set(ids[1] if len(ids) > 1 else
                                (ids[0] if ids else ""))

    # ------------------------------------------------------------------
    # Рисование графа
    # ------------------------------------------------------------------
    def _node_xy(self, node):
        width = max(self.canvas.winfo_width(), 100)
        height = max(self.canvas.winfo_height(), 100)
        return node.get("x", 0.5) * width, node.get("y", 0.5) * height

    def _node_at(self, x, y):
        """Найти узел рядом с точкой (x, y) или None."""
        for node in self.topology["nodes"]:
            nx, ny = self._node_xy(node)
            if (x - nx) ** 2 + (y - ny) ** 2 <= (NODE_RADIUS + 6) ** 2:
                return node
        return None

    def _link_at(self, x, y):
        """Найти связь рядом с точкой (x, y) или None."""
        best, best_dist = None, 12
        nodes = {n["id"]: self._node_xy(n) for n in self.topology["nodes"]}
        for link in self.topology["links"]:
            x1, y1 = nodes[link["from"]]
            x2, y2 = nodes[link["to"]]
            dist = self._point_segment_distance(x, y, x1, y1, x2, y2)
            if dist < best_dist:
                best, best_dist = link, dist
        return best

    @staticmethod
    def _point_segment_distance(px, py, x1, y1, x2, y2):
        """Расстояние от точки до отрезка."""
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy
        if length2 == 0:
            return ((px - x1) ** 2 + (py - y1) ** 2) ** 0.5
        t = max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / length2))
        return (((px - x1 - t * dx) ** 2 + (py - y1 - t * dy) ** 2) ** 0.5)

    def _draw(self):
        self.canvas.delete("all")
        nodes = {n["id"]: self._node_xy(n) for n in self.topology["nodes"]}

        bottleneck_links = set()
        bottleneck_nodes = set()
        if self.last_result is not None:
            _, _, min_cut = self.last_result
            for item in min_cut:
                if item["type"] == "link":
                    bottleneck_links.add(frozenset((item["from"], item["to"])))
                else:
                    bottleneck_nodes.add(item["node"])

        # Сначала связи, потом узлы поверх них.
        for link in self.topology["links"]:
            x1, y1 = nodes[link["from"]]
            x2, y2 = nodes[link["to"]]
            is_cut = frozenset((link["from"], link["to"])) in bottleneck_links
            is_selected = self.selected == ("link", (link["from"], link["to"]))
            color = "red" if is_cut else ("blue" if is_selected else "#333333")
            width = 3 if (is_cut or is_selected) else 2
            self.canvas.create_line(x1, y1, x2, y2, fill=color, width=width)
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            flow_text = ""
            if self.last_result is not None:
                flows = self.last_result[1]
                value = flows.get((link["from"], link["to"]), 0)
                flow_text = f" | поток {self._fmt(value)}"
            self.canvas.create_text(mx, my - 10, text=f"{link['capacity']}{flow_text}",
                                    fill=color, font=("", 10, "bold"))

        for node in self.topology["nodes"]:
            x, y = nodes[node["id"]]
            is_cut = node["id"] in bottleneck_nodes
            is_selected = self.selected == ("node", node["id"])
            outline = "red" if is_cut else ("blue" if is_selected else "black")
            width = 3 if (is_cut or is_selected) else 2
            self.canvas.create_oval(x - NODE_RADIUS, y - NODE_RADIUS,
                                    x + NODE_RADIUS, y + NODE_RADIUS,
                                    fill="#dceeff", outline=outline, width=width)
            self.canvas.create_text(x, y - 6, text=node["id"],
                                    font=("", 12, "bold"))
            self.canvas.create_text(x, y + 10, text=str(node["capacity"]),
                                    font=("", 10))

    @staticmethod
    def _fmt(value):
        """Красиво показать число: 13, а не 13.0."""
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)

    # ------------------------------------------------------------------
    # Мышь: выбор и перетаскивание узлов
    # ------------------------------------------------------------------
    def _on_click(self, event):
        node = self._node_at(event.x, event.y)
        if node is not None:
            self.dragging = node["id"]
            self.selected = ("node", node["id"])
        else:
            link = self._link_at(event.x, event.y)
            if link is not None:
                self.selected = ("link", (link["from"], link["to"]))
            else:
                self.selected = None
        self._update_selected_panel()
        self._draw()

    def _on_drag(self, event):
        if self.dragging is None:
            return
        width = max(self.canvas.winfo_width(), 100)
        height = max(self.canvas.winfo_height(), 100)
        for node in self.topology["nodes"]:
            if node["id"] == self.dragging:
                node["x"] = min(0.95, max(0.05, event.x / width))
                node["y"] = min(0.95, max(0.05, event.y / height))
        self._draw()

    def _on_release(self, event):
        self.dragging = None

    # ------------------------------------------------------------------
    # Панель выбранного элемента
    # ------------------------------------------------------------------
    def _update_selected_panel(self):
        if self.selected is None:
            self.selected_label.config(text="ничего не выбрано")
            self.capacity_var.set("")
            return
        kind, ref = self.selected
        if kind == "node":
            node = next(n for n in self.topology["nodes"] if n["id"] == ref)
            self.selected_label.config(text=f"узел {ref}")
            self.capacity_var.set(str(node["capacity"]))
        else:
            link = next(l for l in self.topology["links"]
                        if (l["from"], l["to"]) == ref)
            self.selected_label.config(text=f"связь {ref[0]} — {ref[1]}")
            self.capacity_var.set(str(link["capacity"]))

    def _on_apply_capacity(self):
        if self.selected is None:
            return
        try:
            value = float(self.capacity_var.get().replace(",", "."))
        except ValueError:
            messagebox.showerror("Ошибка", "Пропускная способность должна быть числом")
            return
        if value < 0:
            messagebox.showerror("Ошибка", "Пропускная способность не может быть отрицательной")
            return
        if value.is_integer():
            value = int(value)
        kind, ref = self.selected
        if kind == "node":
            for node in self.topology["nodes"]:
                if node["id"] == ref:
                    node["capacity"] = value
        else:
            for link in self.topology["links"]:
                if (link["from"], link["to"]) == ref:
                    link["capacity"] = value
        self.last_result = None
        self._draw()

    def _on_delete(self):
        if self.selected is None:
            return
        kind, ref = self.selected
        if kind == "node":
            self.topology["nodes"] = [n for n in self.topology["nodes"]
                                      if n["id"] != ref]
            self.topology["links"] = [l for l in self.topology["links"]
                                      if ref not in (l["from"], l["to"])]
        else:
            self.topology["links"] = [l for l in self.topology["links"]
                                      if (l["from"], l["to"]) != ref]
        self.selected = None
        self.last_result = None
        self._refresh_node_lists()
        self._update_selected_panel()
        self._draw()

    # ------------------------------------------------------------------
    # Добавление узлов и связей
    # ------------------------------------------------------------------
    def _on_add_node(self):
        node_id = simpledialog.askstring("Новый узел", "Имя узла (например, G):",
                                         parent=self)
        if not node_id:
            return
        node_id = node_id.strip()
        if any(n["id"] == node_id for n in self.topology["nodes"]):
            messagebox.showerror("Ошибка", f"Узел {node_id!r} уже существует")
            return
        capacity = simpledialog.askfloat("Новый узел",
                                         "Пропускная способность узла:",
                                         parent=self, initialvalue=5)
        if capacity is None:
            return
        if capacity < 0:
            messagebox.showerror("Ошибка", "Пропускная способность не может быть отрицательной")
            return
        count = len(self.topology["nodes"])
        self.topology["nodes"].append({
            "id": node_id,
            "capacity": int(capacity) if float(capacity).is_integer() else capacity,
            "x": 0.15 + 0.1 * (count % 6),
            "y": 0.5,
        })
        self.last_result = None
        self._refresh_node_lists()
        self._draw()

    def _on_add_link(self):
        u = self.new_from_var.get()
        v = self.new_to_var.get()
        try:
            capacity = float(self.new_cap_var.get().replace(",", "."))
        except ValueError:
            messagebox.showerror("Ошибка", "Пропускная способность должна быть числом")
            return
        if not u or not v:
            messagebox.showerror("Ошибка", "Выберите оба узла связи")
            return
        if u == v:
            messagebox.showerror("Ошибка", "Узел не может быть связан сам с собой")
            return
        if any(frozenset((l["from"], l["to"])) == frozenset((u, v))
               for l in self.topology["links"]):
            messagebox.showerror("Ошибка", f"Связь {u} — {v} уже существует")
            return
        if capacity < 0:
            messagebox.showerror("Ошибка", "Пропускная способность не может быть отрицательной")
            return
        self.topology["links"].append({
            "from": u, "to": v,
            "capacity": int(capacity) if capacity.is_integer() else capacity,
        })
        self.last_result = None
        self._draw()

    # ------------------------------------------------------------------
    # Загрузка и сохранение
    # ------------------------------------------------------------------
    def _on_load(self):
        path = filedialog.askopenfilename(
            title="Загрузить топологию",
            filetypes=[("JSON", "*.json"), ("Все файлы", "*.*")],
            initialdir=APP_DIR)
        if not path:
            return
        try:
            self.topology = load_topology(path)
        except (OSError, ValueError, json.JSONDecodeError) as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить файл:\n{e}")
            return
        self.selected = None
        self.last_result = None
        self._refresh_node_lists()
        self._update_selected_panel()
        self._draw()

    def _on_save(self):
        path = filedialog.asksaveasfilename(
            title="Сохранить топологию",
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("Все файлы", "*.*")],
            initialdir=APP_DIR)
        if not path:
            return
        try:
            save_topology(self.topology, path)
        except (OSError, ValueError) as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить файл:\n{e}")

    # ------------------------------------------------------------------
    # Расчёт
    # ------------------------------------------------------------------
    def _on_calculate(self):
        source = self.source_var.get()
        sink = self.sink_var.get()
        try:
            flow, flows, min_cut = max_flow(self.topology, source, sink)
        except ValueError as e:
            messagebox.showerror("Ошибка", str(e))
            return
        self.last_result = (flow, flows, min_cut)
        self._draw()
        self._show_result(source, sink, flow, flows, min_cut)

    def _show_result(self, source, sink, flow, flows, min_cut):
        lines = [f"Максимальный поток {source} → {sink}: {self._fmt(flow)}",
                 "Метод расчёта: симплекс-метод",
                 "",
                 "Узкое место (минимальный разрез):"]
        if not min_cut:
            lines.append("  нет (поток равен нулю)")
        for item in min_cut:
            if item["type"] == "node":
                lines.append(f"  узел {item['node']} (пропускная способность "
                             f"{self._fmt(item['capacity'])})")
            else:
                lines.append(f"  связь {item['from']} — {item['to']} "
                             f"(пропускная способность "
                             f"{self._fmt(item['capacity'])})")
        lines.append("")
        lines.append("Потоки по связям (поток / пропускная способность):")
        for link in self.topology["links"]:
            value = flows.get((link["from"], link["to"]), 0)
            if value < 0:
                text = f"{link['to']} → {link['from']}: {self._fmt(-value)}"
            else:
                text = f"{link['from']} → {link['to']}: {self._fmt(value)}"
            lines.append(f"  {text} / {self._fmt(link['capacity'])}")
        self.result_text.configure(state=tk.NORMAL)
        self.result_text.delete("1.0", tk.END)
        self.result_text.insert(tk.END, "\n".join(lines))
        self.result_text.configure(state=tk.DISABLED)


if __name__ == "__main__":
    app = App()
    app.mainloop()
