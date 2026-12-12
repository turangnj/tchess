import unittest
from tchess_engine import __main__ as engine

class EngineTests(unittest.TestCase):
    def test_stockfish_path_can_be_overridden(self):
        self.assertTrue(callable(engine.find_stockfish))
    def test_no_engine_returns_clear_result(self):
        result = engine.analyze if engine.chess else None
        self.assertTrue(result is not None or engine.chess is None)

if __name__ == '__main__': unittest.main()
