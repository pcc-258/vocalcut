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
        self.assertNotIn("gpu_dml", vocals.MODEL_CHOICES)
        self.assertIn("gpu_rocm_fast", vocals.MODEL_CHOICES)
        self.assertIn("gpu_rocm", vocals.ROCM_MODELS)
        self.assertEqual(vocals.ROCM_MODELS["gpu_rocm"], "htdemucs_ft")
        self.assertEqual(vocals.ROCM_MODELS["gpu_rocm_fast"], "htdemucs")
        self.assertIn(vocals.DEFAULT_MODEL, vocals.MODEL_CHOICES)

    def test_aweme_id_regex(self) -> None:
        m = re.search(r"(?<!\d)(\d{19})(?!\d)", "https://www.douyin.com/video/7665930064613199114")
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), "7665930064613199114")

    def test_canonicalize_valid_formats(self) -> None:
        canonical = "https://www.douyin.com/video/7665930064613199114"
        for raw in (
            "https://www.douyin.com/video/7665930064613199114?modeFrom=recommend",
            "www.douyin.com/video/7665930064613199114",
            "https://www.douyin.com/?modal_id=7665930064613199199",
            "https://www.iesdouyin.com/share/video/7665930064613199114/",
            "7665930064613199114",
        ):
            target, aweme_id = vocals.canonicalize_douyin_input(raw)
            self.assertTrue(target.startswith("https://www.douyin.com/video/"))
            self.assertEqual(len(aweme_id), 19)
        target, aweme_id = vocals.canonicalize_douyin_input("v.douyin.com/AbC_123/")
        self.assertEqual((target, aweme_id), ("https://v.douyin.com/AbC_123/", ""))

    def test_canonicalize_rejects_truncated_id_instead_of_gpu_error(self) -> None:
        with self.assertRaises(vocals.PipelineError) as ctx:
            vocals.canonicalize_douyin_input("https://www.douyin.com/video/771243126858515210?modeFrom=")
        message = str(ctx.exception)
        self.assertIn("18 位", message)
        self.assertIn("19 位", message)
        self.assertNotIn("GPU", message)

    def test_canonicalize_rejects_note_and_unknown_url(self) -> None:
        with self.assertRaises(vocals.PipelineError) as ctx:
            vocals.canonicalize_douyin_input("https://www.douyin.com/note/7665930064613199114")
        self.assertIn("图文", str(ctx.exception))
        with self.assertRaises(vocals.PipelineError):
            vocals.canonicalize_douyin_input("https://www.douyin.com/user/abc")


if __name__ == "__main__":
    unittest.main()
