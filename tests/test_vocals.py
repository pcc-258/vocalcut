import re
import unittest

import vocals


class VocalsHelpersTestCase(unittest.TestCase):
    def test_looks_like_douyin(self) -> None:
        self.assertTrue(vocals._looks_like_douyin("https://www.douyin.com/video/7665930064613199114"))
        self.assertTrue(vocals._looks_like_douyin("https://v.douyin.com/abcdef/"))
        self.assertTrue(vocals._looks_like_douyin("7665930064613199114"))
        self.assertFalse(vocals._looks_like_douyin("https://example.com/video"))

    def test_safe_name_strips_windows_reserved_characters(self) -> None:
        self.assertEqual(vocals._safe_name('a/b:c*d?e"f<g>h|i'), "a_b_c_d_e_f_g_h_i")
        self.assertEqual(vocals._safe_name("  ..  "), "media")

    def test_gpu_mode_constants(self) -> None:
        self.assertIn("gpu_dml", vocals.MODEL_CHOICES)
        self.assertIn("gpu_rocm", vocals.ROCM_MODELS)
        self.assertEqual(vocals.ROCM_MODELS["gpu_rocm"], "htdemucs_ft")

    def test_aweme_id_regex(self) -> None:
        m = re.search(r"(?<!\d)(\d{19})(?!\d)", "https://www.douyin.com/video/7665930064613199114")
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), "7665930064613199114")


if __name__ == "__main__":
    unittest.main()
