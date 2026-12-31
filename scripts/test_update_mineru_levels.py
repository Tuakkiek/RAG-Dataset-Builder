import unittest

from update_mineru_levels import update_levels


def heading(title, level=2, kind="paragraph_title"):
    return {"type": kind, "level": level, "content": title}


class MineruLevelsTest(unittest.TestCase):
    def test_hierarchy_across_pages(self):
        blocks = [
            heading("Ôn tập Đại số tuyến tính", kind="doc_title"),
            heading("1.4. Ma trận đơn vị và ma trận nghịch đảo"),
            heading("1.4.1. Ma trận đơn vị"),
            heading("1.4.2 Ma trận nghịch đảo"),
            heading("1.5 Ma trận đặc biệt", level=1),
            heading("1.5.1.1 Ví dụ"),
            heading("CHƯƠNG 2: Giải tích"),
            heading("3. Xác suất"),
            heading("3.1 Biến ngẫu nhiên"),
        ]
        doc = {"pages": [{"blocks": blocks[:3]}, {"blocks": blocks[3:]}]}
        update_levels(doc)
        self.assertEqual([b["level"] for b in blocks], [1, 2, 3, 3, 2, 4, 1, 1, 2])
        self.assertFalse(update_levels(doc))

    def test_ambiguous_headings_and_body_stay_unchanged(self):
        blocks = [
            heading("1.2.3 Ví dụ", kind="text"),
            heading("6.825 Techniques in Artificial Intelligence", 1, "doc_title"),
            heading("1. Bước đầu tiên"),
            heading("10.1 Nội dung"),
            heading("2025 Tổng kết"),
            heading("Tham khảo", 3),
            heading("1.2.3.4"),
        ]
        self.assertFalse(update_levels({"pages": [{"blocks": blocks}]}))


if __name__ == "__main__":
    unittest.main()
