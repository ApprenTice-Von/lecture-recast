"""Detect course article changes without modifying local files."""

import argparse
import json

import httpx

from fetch_article import COURSE_URL, ROOT, article_body, discover_articles, download_article, safe_name


def change_reasons(entry, markdown, downloads, work, root):
    previous = work / "metadata.json"
    if not previous.is_file():
        return "new", ["本地尚未抓取"]
    old = json.loads(previous.read_text(encoding="utf-8"))
    # Custom --url imports share the lecture work directory. Never replace them.
    if old["url"] != entry["url"]:
        raise ValueError("本地元数据的 URL 与课程目录不同，保留本地文件，请人工核对")
    reasons = []
    if old["title"] != entry["title"]:
        reasons.append("目录标题变化")
    source = work / "source.md"
    if not source.is_file() or source.read_text(encoding="utf-8") != markdown:
        reasons.append("正文变化或缺失")
    if any(not (root / path).is_file() or (root / path).read_bytes() != content
           for path, content in downloads.items()):
        reasons.append("图片变化或缺失")
    if not (work / "source.html").is_file():
        reasons.append("原始 HTML 缺失")
    return ("updated" if reasons else "unchanged"), reasons


def check_updates(client, root=ROOT):
    report = {"articles": []}
    response = client.get(COURSE_URL)
    response.raise_for_status()
    articles = discover_articles(response.text)
    for entry in articles:
        result = dict(entry)
        work = root / "work" / f"lect{entry['lecture']:02}"
        try:
            response = client.get(entry["url"])
            response.raise_for_status()
            body = article_body(response.content.decode("utf-8-sig"))
            markdown, _, downloads = download_article(client, body, entry["url"], safe_name(entry["title"]))
            status, reasons = change_reasons(entry, markdown, downloads, work, root)
            result.update(status=status, reasons=reasons)
            label = {"new": "新增", "updated": "有更新", "unchanged": "无变化"}[status]
            action = "仅探测，未写入；待 Agent 核对并处理" if status in ("new", "updated") else "仅探测，未写入"
            detail = f"（{'、'.join(reasons)}）" if reasons else ""
            print(f"[第 {entry['lecture']:02} 讲] {entry['title']}：{label}{detail}；{action}", flush=True)
        except (httpx.HTTPError, OSError, ValueError, KeyError) as exc:
            result.update(status="failed")
            print(f"[第 {entry['lecture']:02} 讲] {entry['title']}：失败；{exc}", flush=True)
        report["articles"].append(result)
    return report


def print_summary(report):
    entries = report["articles"]
    counts = {status: sum(item["status"] == status for item in entries)
              for status in ("new", "updated", "unchanged", "failed")}
    pending = [item for item in entries if item["status"] in ("new", "updated")]
    print(f"\n检查完成：共 {len(entries)} 篇，新增 {counts['new']}，更新 {counts['updated']}，"
          f"无变化 {counts['unchanged']}，失败 {counts['failed']}；待 Agent 处理 {len(pending)} 篇。")
    for item in pending:
        print(f"  待处理：第 {item['lecture']:02} 讲（{item['title']}） {item['url']}")
    return 1 if counts["failed"] else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        with httpx.Client(follow_redirects=True, timeout=40,
                          headers={"User-Agent": "lecture-recast/0.1 (update check)"}) as client:
            report = check_updates(client, root=ROOT)
        return print_summary(report)
    except (httpx.HTTPError, OSError, ValueError, KeyError) as exc:
        print(f"检查失败：{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
