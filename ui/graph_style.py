"""神经图视觉样式与自定义规则。

由视图创建时注入，避免使用 SciFiNodeItem 的类级可变状态。
"""


class GraphStyle:
    """神经图的共享视觉配置。"""

    def __init__(self):
        self.font_size = 14
        self.min_size = 35
        self.max_size = 115
        self.min_brightness = 18
        self.max_brightness = 55
        self.max_connections = 1
        self.enable_glow = True
        self.enable_size_sort = True
        self.enable_brightness_sort = True
        self.custom_rules = []

    def set_custom_rules(self, rules):
        self.custom_rules = rules if rules else []

    def get_custom_rules(self):
        return self.custom_rules

    def serialize_rules_to_config(self):
        import json
        return json.dumps(self.custom_rules, ensure_ascii=False)

    def deserialize_rules_from_config(self, json_str):
        import json
        try:
            rules = json.loads(json_str)
            if isinstance(rules, list):
                self.custom_rules = rules
        except Exception:
            pass


# 兼容旧调用：配置页在 K3 前仍通过这个默认样式写入规则。
default_graph_style = GraphStyle()
