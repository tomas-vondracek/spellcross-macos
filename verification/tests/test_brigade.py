import unittest

from verification.brigade import check_meta


class BrigadeTests(unittest.TestCase):
    def test_nonstacking_bonus_and_shared_host(self):
        masks = [7, 0, 0, 1, 0, 0, 3, 0, 0, 1, 0, 0]
        rows = [[i+1, 1+i//3, 3, 4, 3, mask] for i, mask in enumerate(masks)]
        check_meta('full', rows)
        for column, value in ((0, 2), (1, 2), (2, 2), (3, 7), (4, 5), (5, 1)):
            with self.subTest(column=column), self.assertRaises(ValueError):
                broken = [r[:] for r in rows]
                broken[0][column] = value
                check_meta('full', broken)

    def test_withdrawing_host_disables_only_affected_subtree(self):
        rows = [[2, 1, 0, 0, 0, 0], [3, 1, 0, 0, 0, 0],
                [4, 2, 1, 1, 1, 1], [5, 2, 1, 1, 1, 0], [6, 2, 1, 1, 1, 0],
                [7, 3, 2, 2, 1, 3], [8, 3, 2, 2, 1, 0], [9, 3, 2, 2, 1, 0],
                [10, 4, 2, 2, 1, 1], [11, 4, 2, 2, 1, 0], [12, 4, 2, 2, 1, 0]]
        check_meta('withdrawn', rows)
        with self.assertRaises(ValueError):
            check_meta('short', rows)
        rows[5][2:5] = [1, 1, 1]
        with self.assertRaises(ValueError):
            check_meta('withdrawn', rows)
