import io
import sys
import unittest
from pathlib import Path

import httpx
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fetch_article import article_body, convert_article, discover_articles, discover_labs, download_article, reading_minutes, markdown_destination


class ConversionTests(unittest.TestCase):
    def test_discover_articles_preserves_part_number_and_source_heading(self):
        url = "https://jyywiki.cn/GSE/2026/lect3.md"
        for href in ("lect3.md", "/GSE/2026/lect3.md", url):
            with self.subTest(href=href):
                entries = discover_articles('<nav><a href="lect3.md">导航文字</a></nav>'
                                            '<div class="wiki"><h1>课程</h1>'
                                            f'<a href="{href}">版本管理 (1)</a></div>')
                self.assertEqual(entries, [{"lecture": 3, "title": "版本管理 (1)", "url": url}])
                body = article_body('<div class="wiki"><h1>版本管理</h1><p>正文</p></div>')
                self.assertEqual(body.h1.get_text(strip=True), "版本管理")
                markdown, _ = convert_article(body, url, entries[0]["title"], lambda *args: None)
                self.assertTrue(markdown.startswith("# 版本管理\n"))

    def test_missing_or_conflicting_catalogue_entries_are_reported(self):
        with self.assertRaisesRegex(ValueError, "课程目录"):
            discover_articles('<div class="wiki"><h1>课程</h1></div>')
        with self.assertRaisesRegex(ValueError, "冲突"):
            discover_articles('<div class="wiki"><h1>课程</h1><a href="lect3.md">标题一</a><a href="lect3.md">标题二</a></div>')

    def convert(self, fragment, download=lambda url, name: None):
        body = article_body(f'<nav>不要抓取导航</nav><div class="wiki"><h1>测试文章</h1>{fragment}</div>')
        return convert_article(body, "https://jyywiki.cn/GSE/2026/lect5.md", "测试文章", download)

    def test_structure_code_links_and_table(self):
        md, *_ = self.convert('<h2>小节</h2><p>原文<strong>强调</strong>和<a href="../">来源</a>。</p>'
                              '<pre><code class="language-python">x = "```"\nif x &lt; y:\n    a_b = 1\n</code></pre>'
                              '<ul><li>甲</li><li>乙</li></ul><table><tr><th>列</th></tr><tr><td>值</td></tr></table>')
        self.assertIn('## 小节', md)
        self.assertIn('原文**强调**和[来源](https://jyywiki.cn/GSE/)。', md)
        self.assertIn('````python\nx = "```"\nif x < y:\n    a_b = 1\n````', md)
        self.assertIn('- 甲\n- 乙', md)
        self.assertIn('| 列 |', md)
        self.assertIn('| 值 |', md)
        self.assertNotIn('不要抓取导航', md)

    def test_images_are_shared_local_paths_with_unique_filenames(self):
        downloaded = []
        md, images = self.convert('<p><img src="/a/图.png?v=1" alt="图示">'
                                  '<img src="/a/图.png?v=1"><img src="/b/图.png?v=2"></p>',
                                  lambda url, name: downloaded.append((url, name)))
        self.assertEqual(len(downloaded), 2)
        self.assertEqual(len(images), 2)
        self.assertNotEqual(downloaded[0][1], downloaded[1][1])
        self.assertIn(f'![图示](../Assets/测试文章/{downloaded[0][1]})', md)
        self.assertEqual(md.count('../Assets/测试文章/'), 3)

    def test_nested_image_remains_an_image(self):
        md, *_ = self.convert('<p><a href="/original"><span><img alt="嵌套图" src="/image.png"></span></a></p>')
        self.assertIn('![嵌套图](../Assets/测试文章/', md)

    def test_katex_and_mathjax_keep_tex_once(self):
        md, *_ = self.convert(r'<p>行内 <span class="katex"><span>重复显示内容</span><annotation encoding="application/x-tex">x_i^2</annotation></span>。</p>'
                              r'<span class="katex-display"><span class="katex"><annotation encoding="application/x-tex">\frac{a_b}{c}</annotation></span></span>'
                              r'<p>还有 \(a_b\) 和 $q_r$。</p><p>\[x_y = 1\]</p>'
                              r'<script type="math/tex; mode=display">s_t=2</script>'
                              r'<pre><code>\(code_only\) $$literal$$</code></pre>')
        self.assertIn('$x_i^2$', md)
        self.assertEqual(md.count(r'\frac{a_b}{c}'), 1)
        self.assertIn('$$\n' + r'\frac{a_b}{c}' + '\n$$', md)
        self.assertIn('$a_b$', md)
        self.assertIn('$q_r$', md)
        self.assertIn('$$\nx_y = 1\n$$', md)
        self.assertIn('$$\ns_t=2\n$$', md)
        self.assertIn(r'\(code_only\) $$literal$$', md)
        self.assertNotIn('重复显示内容', md)
        self.assertNotIn('LECTUREMATHTOKEN', md)

    def test_unrecognized_body_fails_instead_of_converting_navigation(self):
        with self.assertRaisesRegex(ValueError, '正文'):
            article_body('<h1>错误页面</h1>')

    def test_reading_time_is_at_least_one_and_counts_mixed_language(self):
        self.assertEqual(reading_minutes(''), 1)
        self.assertEqual(reading_minutes('中文 hello world'), 1)
        self.assertEqual(reading_minutes('字' * 401), 2)

    def test_destination_with_spaces_or_parentheses_remains_valid_markdown(self):
        self.assertEqual(markdown_destination('../Assets/版本管理 (1)/cover.png'),
                         '<../Assets/版本管理 (1)/cover.png>')

    def test_download_failure_is_not_silently_dropped(self):
        def fail(*args):
            raise OSError('下载失败')
        with self.assertRaisesRegex(OSError, '下载失败'):
            self.convert('<img src="/a.png">', fail)

    def test_discover_labs_normalizes_colon_and_box_becomes_blockquote(self):
        entries = discover_labs('<div class="wiki"><h1>课程</h1>'
                                '<a href="lect1.md">讲义</a>'
                                '<a href="lab1.md">Lab1: 个人数字助手</a></div>')
        self.assertEqual(entries, [{"lab": 1, "title": "Lab1 - 个人数字助手", "url": "https://jyywiki.cn/GSE/2026/lab1.md"}])
        md, *_ = self.convert('<div class="box blue-box"><div><span>🗒️</span><span><b>实验要求：标题</b></span>'
                              '<div><p>第一段说明。</p></div></div></div>')
        self.assertIn('> 🗒️**实验要求：标题**\n>\n> 第一段说明。', md)

    def test_webp_image_is_converted_to_png(self):
        buf = io.BytesIO()
        Image.new("RGB", (2, 2), (10, 20, 30)).save(buf, format="WEBP")
        webp_bytes = buf.getvalue()
        transport = httpx.MockTransport(lambda req: httpx.Response(200, content=webp_bytes, headers={"content-type": "image/webp"}))
        body = article_body('<div class="wiki"><h1>测试</h1><p><img src="demo.webp" alt="图"></p></div>')
        with httpx.Client(transport=transport) as client:
            md, images, downloads = download_article(client, body, "https://jyywiki.cn/GSE/2026/lab1.md", "测试")
        self.assertEqual(len(images), 1)
        self.assertTrue(images[0]["file"].endswith(".png"))
        self.assertIn(".png)", md)
        saved_bytes = next(iter(downloads.values()))
        self.assertTrue(saved_bytes.startswith(b"\x89PNG\r\n\x1a\n"))


if __name__ == '__main__':
    unittest.main()
