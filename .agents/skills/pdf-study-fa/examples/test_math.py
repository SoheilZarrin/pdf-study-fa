"""Check the rendered notation, translation invariants and unsafe input path."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import study
from study_math import inline_math, mathml

NS={'m':'http://www.w3.org/1998/Math/MathML'}

class ProseMathTests(unittest.TestCase):
    def test_signed_scalar_keeps_sign_in_ltr_isolate(self):
        self.assertEqual(study.plain_text_html('-0.198020'), '<bdi dir="ltr">-0.198020</bdi>')
        self.assertEqual(study.plain_text_html('−0.2'), '<bdi dir="ltr">−0.2</bdi>')

    def test_contract_has_real_indices(self):
        tree=ET.fromstring(mathml(r'w_t^c=\mathbb{E}_{t-1}\omega_t^*+\mathbb{E}_{t-1}p_t',display='inline'))
        self.assertEqual(tree.attrib['display'],'inline')
        self.assertEqual(len(tree.findall('.//m:msubsup',NS)),2)
        self.assertEqual(len(tree.findall('.//m:msub',NS)),3)
        self.assertNotIn('_',''.join(tree.itertext()))
        self.assertNotIn('^',''.join(tree.itertext()))

    def test_fractions_accents_and_inline_flow(self):
        result=study.prose_html(r'قیمت \(\bar{p}_{t-1}\) و نسبت \(\frac{1-\omega}{\omega}\) را مقایسه کن.')
        self.assertEqual(result.count('class="study-inline-math"'),2)
        self.assertIn('<mfrac>',result)
        self.assertIn('<mover',result)
        self.assertNotIn('display="block"',result)
        self.assertIn('را مقایسه کن.',result)

    def test_raw_or_unclosed_math_is_rejected(self):
        for text in ['فرمول w_t^c است.',r'فرمول \(p_t است.',r'فرمول p_t\) است.']:
            with self.subTest(text=text),self.assertRaises(ValueError):study.prose_html(text)

    def test_literal_html_is_not_executed(self):
        result=study.prose_html(r'<script>alert(1)</script> و \(x<y\)')
        self.assertNotIn('<script>',result)
        self.assertNotIn('<script',result)
        self.assertIn('&lt;',result)

    def test_translated_prose_cannot_change_inline_math(self):
        source=r'The rate is \(r_t=2\).'
        study.compare_translation(source,r'نرخ \(r_t=2\) است.','lesson.text',True)
        with self.assertRaises(ValueError):
            study.compare_translation(source,r'نرخ \(r_t=3\) است.','lesson.text',True)

    def test_footnotes_and_block_math_still_work(self):
        notes=study.ChapterFootnotes(1)
        result=notes.text(r'انتظار[[Expectation]] برابر \(\mathbb{E}_{t-1}p_t\) است.')
        self.assertIn('href="#term-1-1"',result)
        self.assertIn('display="inline"',result)
        self.assertIn('display="block"',study.display_math(r'x^2'))

if __name__=='__main__':unittest.main()
