"""scripts/check_env_example.py finds every way the server reads the environment."""
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_env_example.py"
_spec = importlib.util.spec_from_file_location("check_env_example", SCRIPT)
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)


def names(source):
    return [name for _, name in check.find_reads(source)]


def test_finds_each_kind_of_read():
    for source in ('os.environ.get("A", "x")', 'os.environ["A"]', 'os.getenv("A")',
                   'environ.get("A")', 'getenv("A")', '"A" in os.environ',
                   'os.environ.get(\n    "A"\n)'):
        assert names(source) == ["A"], source


def test_flags_names_it_cannot_read():
    assert names("os.environ.get(name)") == [check.DYNAMIC]


def test_ignores_other_code():
    assert names('request.environ.get("A")\nsettings.get("A")\n# os.environ["A"]') == []


def test_example_matches_the_server():
    assert check.main() == 0
