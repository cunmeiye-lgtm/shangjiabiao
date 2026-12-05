"""Title repetition checks must not become an arbitrary Chinese n-gram ban."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import business


class TitleDescriptorTests(unittest.TestCase):
    def test_repeated_description_is_rejected(self):
        titles = [
            '纹身贴纸太极道字山峰龙纹竹叶墨圈墨圈笔触手背中式图案装饰',
            '纹身贴纸黑色太极道字山峰竹叶水墨水墨意境手背国风图案装饰',
            '纹身贴黑色玫瑰线条蝴蝶轮廓小臂线条装饰国风艺术图案贴纸',
        ]
        for title in titles:
            with self.subTest(title=title):
                self.assertTrue(26 <= len(title) <= 30)
                with self.assertRaisesRegex(ValueError, '重复描述词'):
                    business.validate_titles([title], 1)

    def test_repetition_across_punctuation_is_not_hidden(self):
        title = '纹身贴黑色玫瑰线条，蝴蝶轮廓小臂线条装饰国风艺术图案贴纸'
        with self.assertRaisesRegex(ValueError, '重复描述词'):
            business.validate_titles([title], 1)

    def test_real_patterns_and_repeated_characters_remain_valid(self):
        titles = [
            '纹身贴纸黑色太极道字山峰竹叶水墨手背局部贴饰个性创意点缀',
            '纹身贴花花草草黑色玫瑰蝴蝶线描小臂局部装饰自然艺术风格',
            '纹身贴星星月亮黑色手绘线条小臂局部图案装饰个性创意风格',
        ]
        business.validate_titles(titles, len(titles))

    def test_description_can_appear_once_in_different_titles(self):
        titles = [
            '纹身贴黑色玫瑰蝴蝶线条小臂局部装饰自然艺术风格个性图案',
            '纹身贴黑色莲花竹叶线条手背局部装饰中式艺术风格个性图案',
        ]
        business.validate_titles(titles, len(titles))


if __name__ == '__main__':
    unittest.main()
