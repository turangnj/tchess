import unittest
import cv2
import numpy as np

from tchess_engine.board_detector import _cells, _bootstrap, _advance


class BoardDetectorTests(unittest.TestCase):
    def test_start_position_bootstraps_white_orientation(self):
        image = np.zeros((800, 800, 3), dtype=np.uint8)
        for row in range(8):
            for col in range(8):
                value = 220 if (row + col) % 2 == 0 else 100
                image[row * 100:(row + 1) * 100, col * 100:(col + 1) * 100] = value
        for row in (0, 1, 6, 7):
            for col in range(8):
                value = 20 if row < 2 else 245
                cv2.circle(image, (col * 100 + 50, row * 100 + 50), 22, (value, value, value), -1)
        cells = _cells(image, 0, 0, 800)
        board, flipped = _bootstrap(cells)
        self.assertIsNotNone(board)
        self.assertFalse(flipped)
        self.assertEqual(board.fen().split()[0], 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR')

    def test_legal_move_is_followed_after_start_position(self):
        image = np.zeros((800, 800, 3), dtype=np.uint8)
        for row in range(8):
            for col in range(8):
                value = 220 if (row + col) % 2 == 0 else 100
                image[row * 100:(row + 1) * 100, col * 100:(col + 1) * 100] = value
        for row in (0, 1, 6, 7):
            for col in range(8):
                value = 20 if row < 2 else 245
                cv2.circle(image, (col * 100 + 50, row * 100 + 50), 22, (value, value, value), -1)
        # e2-e4: both squares have the same light-square background.
        image[400:500, 400:500] = image[600:700, 400:500]
        image[600:700, 400:500] = 220
        cells = _cells(image, 0, 0, 800)
        next_board = _advance('rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1', cells, False)
        self.assertIsNotNone(next_board)
        self.assertEqual(next_board.fen().split()[0], 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR')


if __name__ == '__main__':
    unittest.main()
