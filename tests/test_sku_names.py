"""Public SKU display-name rules; shipping codes remain a separate value."""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
import business
import preserve_xlsx
from test_preserve_xlsx import fixture


class SkuNameValidationTests(unittest.TestCase):
    def test_descriptions_quantities_and_normal_english_are_allowed(self):
        names = ['随机一张', 'LOVE 2张', '3D花纹', '黑红爱心与星芒 2张【各1张】']
        business.validate_sku_names(names)

    def test_thirty_unicode_characters_are_allowed(self):
        name = '甲' * 29 + '🌸'
        self.assertEqual(len(name), 30)
        business.validate_sku_names([name])

    def test_thirty_one_unicode_characters_are_rejected(self):
        name = '甲' * 30 + '🌸'
        self.assertEqual(len(name), 31)
        with self.assertRaises(ValueError):
            business.validate_sku_names([name])

    def test_brackets_spaces_and_quantity_count_towards_thirty(self):
        name = '甲' * 25 + ' (2张)'
        self.assertEqual(len(name), 30)
        business.validate_sku_names([name])
        with self.assertRaises(ValueError):
            business.validate_sku_names(['甲' + name])

    def test_empty_or_whitespace_only_names_are_rejected(self):
        for name in ['', ' ', '\t', '\n', '\u3000']:
            with self.subTest(name=repr(name)), self.assertRaises(ValueError):
                business.validate_sku_names([name])

    def test_surrounding_whitespace_is_not_silently_stripped(self):
        for name in [' 爱心', '爱心 ', '\u3000爱心', '爱心\u00a0']:
            names = [name]
            with self.subTest(name=repr(name)), self.assertRaises(ValueError):
                business.validate_sku_names(names)
            self.assertEqual(names, [name])

    def test_nontext_names_are_rejected_as_validation_errors(self):
        for name in [None, 123, 2.5, True, b'LOVE', ['爱心'], {'name': '爱心'}]:
            with self.subTest(name=repr(name)), self.assertRaises(ValueError):
                business.validate_sku_names([name])

    def test_control_characters_inside_names_are_rejected(self):
        for char in ['\x00', '\t', '\n', '\r', '\x7f', '\x85']:
            with self.subTest(char=repr(char)), self.assertRaises(ValueError):
                business.validate_sku_names(['爱' + char + '心'])

    def test_invisible_format_characters_inside_names_are_rejected(self):
        for char in ['\u200b', '\u200c', '\u200d', '\u202e', '\ufeff', '\u2060']:
            with self.subTest(char=repr(char)), self.assertRaises(ValueError):
                business.validate_sku_names(['爱' + char + '心'])

    def test_different_products_cannot_share_identical_display_names(self):
        with self.assertRaises(ValueError):
            business.validate_sku_names(['玫黑翼纹 2张', '玫黑翼纹 2张'],
                                        codes=('XH0804', 'XH0805'))

    def test_distinct_descriptions_can_share_quantity(self):
        business.validate_sku_names(['玫红心纹 2张', '黑色星芒 2张'],
                                    codes=('XH0804', 'XH0805'))

    def test_common_product_codes_and_short_codes_are_not_display_names(self):
        for code in ['XH0804', 'A2004', 'CS-M-H-BH0096', 'GN-S-1']:
            for name in [code, '爱心' + code, '【' + code + '】2张']:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    business.validate_sku_names([name])

    def test_code_detection_covers_lowercase_and_fullwidth_variants(self):
        for code in ['xh0804', 'a2004', 'cs-m-h-bh0096', 'gn-s-1',
                     'ＸＨ０８０４', 'Ａ２００４', 'ＣＳ－Ｍ－Ｈ－ＢＨ００９６', 'ｇｎ－ｓ－１']:
            with self.subTest(code=code), self.assertRaises(ValueError):
                business.validate_sku_names(['爱心 ' + code])

    def test_combination_encoding_is_rejected_in_display_names(self):
        for name in ['XH0804+XH0805', '(A2004+A2064)*2',
                     '组合【CS-M-H-BH0096+GN-S-1】', '（ｘｈ０８０４＋ｘｈ０８０５）＊２']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                business.validate_sku_names([name])

    def test_actual_supplied_code_is_rejected_even_without_generic_shape(self):
        for name in ['专属爱心 SPECIAL', '专属爱心 ｓｐｅｃｉａｌ']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                business.validate_sku_names([name], codes=('SPECIAL',))

    def test_actual_numeric_code_is_rejected_at_exact_ascii_token_boundaries(self):
        for name in ['1234', '爱心1234', '爱心 (1234)', '爱心【１２３４】', '1234+5678']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                business.validate_sku_names([name], codes=('1234',))

    def test_actual_alphanumeric_code_is_rejected_after_quantity_prefix(self):
        for name in ['2XH0804', '２ｘｈ０８０４']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                business.validate_sku_names([name], codes=('XH0804',))

    def test_numeric_code_substrings_are_not_false_positives(self):
        business.validate_sku_names(['12345朵花', '91234颗星', 'LOVE 2张', '3D花纹'],
                                    codes=('1234',))

    def test_valid_names_are_preserved_without_rewriting(self):
        names = ['爱心 (2张)', 'LOVE 2张', '3D花纹']
        codes = ['XH0804', 'XH0805']
        business.validate_sku_names(names, codes=codes)
        self.assertEqual(names, ['爱心 (2张)', 'LOVE 2张', '3D花纹'])
        self.assertEqual(codes, ['XH0804', 'XH0805'])

    def test_rejected_long_name_is_not_automatically_truncated(self):
        original = '甲' * 31
        names = [original]
        with self.assertRaises(ValueError):
            business.validate_sku_names(names)
        self.assertEqual(names, [original])

    def test_display_validation_does_not_change_shipping_code_serialization(self):
        codes = ['XH0804', 'A2004']
        specs = business.sku_specs(codes, codes[0])
        before = [business.fixed_code(spec) for spec in specs]
        business.validate_sku_names(['爱心单张', '爱心星芒各一张', '爱心星芒各两张',
                                     '爱心星芒各三张', '爱心星芒各四张'], codes=codes)
        self.assertEqual([business.fixed_code(spec) for spec in specs], before)
        self.assertEqual(before, ['XH0804', 'XH0804+A2004', '(XH0804+A2004)*2',
                                  '(XH0804+A2004)*3', '(XH0804+A2004)*4'])


class NativeSkuNameGateTests(unittest.TestCase):
    def prepare_sku_fixture(self, root, operation, value, target='A2'):
        source = root / 'source.xlsx'
        fixture(source, legacy_title='旧名称XH0804')
        with zipfile.ZipFile(source) as archive:
            parts = {name: data.replace('标题*'.encode(), 'SKU名称'.encode())
                     .replace(b'name="SPU"', b'name="SKU"')
                     for name in archive.namelist() for data in [archive.read(name)]}
        with zipfile.ZipFile(source, 'w') as archive:
            for name, data in parts.items():
                archive.writestr(name, data)
        config = {'source': str(source), 'output': str(root / 'out.xlsx'),
                  'operation': operation,
                  'headers': {'SKU': ['SKU名称', '保存草稿箱', '说明']}}
        if operation == 'batch':
            config['sheets'] = {'SKU': {'rows': [[value, 0, None]], 'seed_rows': [2]}}
        else:
            config['changes'] = [{'sheet': 'SKU', 'cell': target, 'value': value}]
        return preserve_xlsx.prepare(config, root / 'work')

    def test_native_batch_and_patch_reject_overlong_sku_names(self):
        for operation in ['batch', 'patch']:
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(ValueError, '30'):
                    self.prepare_sku_fixture(Path(tmp), operation, '甲' * 31)

    def test_native_batch_and_patch_reject_codes_in_sku_names(self):
        for operation in ['batch', 'patch']:
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(ValueError, '编码|短码'):
                    self.prepare_sku_fixture(Path(tmp), operation, '爱心XH0804 2张')

    def test_other_field_patch_preserves_legacy_sku_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            prepared = self.prepare_sku_fixture(Path(tmp), 'patch', 'XH0804', target='C2')
            self.assertEqual(preserve_xlsx.read_cells(prepared['snapshot'], 'SKU', ['A2']),
                             ['旧名称XH0804'])

    def test_native_batch_and_patch_accept_valid_descriptions(self):
        for operation in ['batch', 'patch']:
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as tmp:
                self.prepare_sku_fixture(Path(tmp), operation, 'LOVE 2张')


if __name__ == '__main__':
    unittest.main()
