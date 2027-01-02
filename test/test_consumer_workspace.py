"""Exercise isolation and dependency selection before building external consumers."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from consumer_workspace import dependencies, stage


class ConsumerWorkspace(unittest.TestCase):
    def test_diamond_aliases_test_dependencies_and_nested_paths(self):
        def node(name, path, deps=(), tests=()):
            def edges(names):
                return [{"kind": "workspace", "target": key} for key in names]
            return dict(name=name, dir="packages/" + path, deps=edges(deps), test_deps=edges(tests))

        root = node("app", "app", ["left", "right"], ["test-api"])
        root["deps"].append({"kind": "blood", "name": "yaml"})
        graph = {"members": [
            root, node("left", "left", ["store"]), node("right", "right", ["store"]),
            node("store", "db/store"), node("test-api", "test"), node("unused", "other"),
        ]}
        self.assertEqual(dependencies(graph, ["app", "app"]), [
            "packages/app", "packages/db/store", "packages/left", "packages/right", "packages/test"
        ])
        graph["members"][3]["dir"] = "../outside"
        with self.assertRaises(ValueError):
            dependencies(graph, ["app"])
        with self.assertRaises(KeyError):
            dependencies(graph, ["missing"])

    def test_downstream_graphs_include_artifacts_only_when_reachable(self):
        for names, durable in [
            (["testing", "model", "plan"], False),
            (["testing", "flow", "engine"], True),
            (["gateway"], True),
            (["fs", "registry"], False),
            (["fs", "registry", "fs.directive"], True),
            (["eval-agent"], True),
        ]:
            with self.subTest(names=names), TemporaryDirectory() as directory:
                root = Path(directory)
                stage(root, [], names)
                graph = json.loads(subprocess.check_output(
                    ["blood", "--frozen", "pkg", "graph", "--json"], cwd=root
                ))
                actual = {row["name"] for row in graph["members"]}
                self.assertTrue(set(names) <= actual)
                self.assertEqual("engine-store" in actual, durable)
                self.assertEqual("artifacts" in actual, durable)
                self.assertNotIn("cli", actual)


if __name__ == "__main__":
    unittest.main()
