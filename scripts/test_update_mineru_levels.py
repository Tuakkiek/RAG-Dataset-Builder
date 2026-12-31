import unittest

from update_mineru_levels import update_levels


def heading(title, level=2, kind="paragraph_title"):
    return {"type": kind, "level": level, "content": title}


class MineruLevelsTest(unittest.TestCase):
    def test_linear_algebra_chapter(self):
        blocks = [
            heading("Ôn tập Đại số tuyến tính", kind="doc_title"),
            heading("1.1. Lưu ý về ký hiệu", 1),
            heading("1.2. Chuyển vị và Hermitian"),
            heading("1.3. Phép nhân hai ma trận"),
            heading("1.4. Ma trận đơn vị và ma trận nghịch đảo"),
            heading("1.4.1. Ma trận đơn vị"),
            heading("1.4.2. Ma trận nghịch đảo"),
            heading("1.5. Một vài ma trận đặc biệt khác"),
            heading("1.5.1. Ma trận đường chéo"),
        ]
        update_levels({"pages": [{"blocks": blocks}]})
        self.assertEqual([b["level"] for b in blocks], [1, 2, 2, 2, 2, 3, 3, 2, 3])

    def test_ocr_appendices_and_math(self):
        blocks = [
            heading("Chöông 1 : Toång Quan"),
            heading("CHAPTER - 2"),
            heading("1.2.3.Ví dụ"),
            heading("1.2.2.4Phép kéo theo"),
            heading("2.7.1 .4. Giai đoạn khai phá dữ liệu"),
            heading("2.4.2. $f(x)$"),
            heading("A.1.2 3D Models"),
            heading("III.4.1. Giới thiệu"),
        ]
        doc = {"pages": [{"blocks": blocks}]}
        update_levels(doc)
        self.assertEqual([b["level"] for b in blocks], [1, 1, 3, 4, 4, 3, 3, 3])
        self.assertFalse(update_levels(doc))

    def test_only_sequential_page_openers_are_chapters(self):
        pages = [{"blocks": [heading(f"{i}. Title")]} for i in range(1, 6)]
        pages[2]["blocks"].append(heading("2. List item"))
        doc = {"pages": pages}
        self.assertFalse(update_levels({"pages": pages[:4]}))
        update_levels(doc)
        self.assertEqual([p["blocks"][0]["level"] for p in pages], [1] * 5)
        self.assertEqual(pages[2]["blocks"][1]["level"], 2)
        self.assertFalse(update_levels(doc))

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
            heading("1.2.2025 Tổng kết"),
            heading("1.2.3. Mục trong đầu trang", kind="header"),
            heading("1.2.3. Chú thích", kind="caption"),
        ]
        self.assertFalse(update_levels({"pages": [{"blocks": blocks}]}))


if __name__ == "__main__":
    unittest.main()
