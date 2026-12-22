"""Static contract checks for T-016 brand assets, website and report page.

非实机证据 / NOT real-device evidence: pure file/XML/CSS/JS static checks; no
browser, no product and no live API is exercised in this module.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parents[2] / "web"
ASSETS = WEB_DIR / "assets"
SITE = WEB_DIR / "site"
REPORT = WEB_DIR / "report"

SVG_NS = "{http://www.w3.org/2000/svg}"


def _root(path: Path) -> ET.Element:
    return ET.parse(path).getroot()


def _all_tags(root: ET.Element) -> list[str]:
    return [element.tag.replace(SVG_NS, "") for element in root.iter()]


def _attrs(root: ET.Element, key: str) -> list[str]:
    values: list[str] = []
    for element in root.iter():
        value = element.attrib.get(key)
        if value is not None:
            values.append(value)
    return values


def _assert_clean_svg(path: Path, root: ET.Element) -> str:
    raw = path.read_text(encoding="utf-8")
    tags = _all_tags(root)
    assert "svg" in tags
    for forbidden in (
        "linearGradient",
        "radialGradient",
        "filter",
        "feDropShadow",
        "feGaussianBlur",
        "image",
        "script",
        "foreignObject",
        "mask",
    ):
        assert forbidden not in tags, f"{path.name} must not contain <{forbidden}>"
    assert not _attrs(root, "stroke"), f"{path.name} must not use strokes"
    assert not _attrs(root, "filter"), f"{path.name} must not use filters/shadows"
    assert not _attrs(root, "href"), f"{path.name} must not use href"
    assert not _attrs(root, "{http://www.w3.org/1999/xlink}href")
    stripped = raw.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in stripped and "https://" not in stripped
    assert "url(" not in raw
    return raw


def test_logo_mark_is_valid_two_solid_color_check_and_pointer_mark() -> None:
    path = ASSETS / "brand" / "logo-mark.svg"
    root = _root(path)
    _assert_clean_svg(path, root)
    assert root.attrib.get("viewBox") == "0 0 32 32"
    assert root.attrib.get("width") == "32" and root.attrib.get("height") == "32"
    paths = [element for element in root if element.tag == SVG_NS + "path"]
    assert len(paths) == 2, "two separate pointer shapes"
    fills = [element.attrib.get("fill") for element in paths]
    assert all(re.fullmatch(r"#[0-9A-Fa-f]{6}", fill or "") for fill in fills)
    assert len(set(fills)) == 2, "exactly two solid colors"
    assert "transparent" not in path.read_text(encoding="utf-8").lower()
    assert all(tag not in _all_tags(root) for tag in ("rect", "polygon", "circle", "ellipse", "line"))
    raw = path.read_text(encoding="utf-8")
    assert "pointer-top-left" in raw and "pointer-bottom-right" in raw


def test_logo_mark_dark_variant_is_monochrome_current_color() -> None:
    path = ASSETS / "brand" / "logo-mark-dark.svg"
    root = _root(path)
    _assert_clean_svg(path, root)
    assert root.attrib.get("viewBox") == "0 0 32 32"
    paths = [element for element in root if element.tag == SVG_NS + "path"]
    assert len(paths) == 2
    assert all(element.attrib.get("fill") == "currentColor" for element in paths)
    assert "currentColor" in path.read_text(encoding="utf-8")
    raw = path.read_text(encoding="utf-8")
    assert "#191B1E" not in raw and "#2455C3" not in raw


def test_logo_lockup_dimensions_wordmark_and_geometry() -> None:
    path = ASSETS / "brand" / "logo.svg"
    root = _root(path)
    _assert_clean_svg(path, root)
    assert root.attrib.get("data-mark-size") == "28"
    assert root.attrib.get("data-gap") == "8"
    assert root.attrib.get("data-wordmark-size") == "22"
    texts = [element for element in root.iter() if element.tag == SVG_NS + "text"]
    assert len(texts) == 1
    assert (texts[0].text or "").strip() == "TapJury"
    assert texts[0].attrib.get("font-size") == "22"
    assert texts[0].attrib.get("font-weight") == "600"
    assert float(texts[0].attrib.get("x", "0")) == 36.0  # 28 mark + 8 gap
    groups = [element for element in root.iter() if element.tag == SVG_NS + "g"]
    assert any("scale(0.875)" in grp.attrib.get("transform", "") for grp in groups)  # 28/32
    paths = [element for element in root.iter() if element.tag == SVG_NS + "path"]
    assert len(paths) == 2
    assert {p.attrib.get("fill") for p in paths} == {"#191B1E", "#2455C3"}


def test_favicon_is_valid_legible_small_with_dark_support() -> None:
    path = ASSETS / "brand" / "favicon.svg"
    root = _root(path)
    _assert_clean_svg(path, root)
    assert root.attrib.get("viewBox") == "0 0 32 32"
    paths = [element for element in root.iter() if element.tag == SVG_NS + "path"]
    assert len(paths) >= 2
    fills = {p.attrib.get("fill") for p in paths}
    assert fills == {"#191B1E", "#2455C3"}
    raw = path.read_text(encoding="utf-8")
    assert "prefers-color-scheme: dark" in raw
    assert "#F8F8F4" in raw
    styles = [element for element in root.iter() if element.tag == SVG_NS + "style"]
    assert styles and "prefers-color-scheme: dark" in (styles[0].text or "")


def test_tokens_css_has_brand_palette_identity_status_type_spacing_radius_focus_motion() -> None:
    path = ASSETS / "tokens.css"
    raw = path.read_text(encoding="utf-8")
    required_hexes = {
        "--canvas": "#F8F8F4",
        "--paper": "#FFFFFF",
        "--text": "#191B1E",
        "--text-secondary": "#565C63",
        "--divider": "#D8DAD5",
        "--input-border": "#747A78",
        "--user-c1": "#2455C3",
        "--user-c2": "#A33E08",
        "--user-c3": "#7340AC",
        "--user-c4": "#006B62",
        "--user-c5": "#A42157",
        "--status-pass": "#166444",
        "--status-fail": "#AC2929",
        "--status-blocked": "#855300",
        "--status-not-run": "#626871",
    }
    for variable, value in required_hexes.items():
        assert re.search(
            re.escape(variable) + r"\s*:\s*" + re.escape(value), raw, flags=re.IGNORECASE
        ), f"missing {variable}: {value}"
    assert raw.count("#FFFFFF") >= 5  # white text on all five identity colors
    for variable in ("--font-size-hero", "--line-height-hero", "--font-size-body", "--line-height-body", "--font-size-control"):
        assert variable in raw
    assert ": 52px" in raw and ": 64px" in raw and ": 32px" in raw and ": 42px" in raw
    for space in ("4px", "8px", "12px", "16px", "24px", "32px", "48px", "64px"):
        assert space in raw
    assert re.search(r"--radius(?:-md)?\s*:\s*8px", raw)
    assert ":focus-visible" in raw
    assert "--focus-ring" in raw and "--focus-halo" in raw
    assert "prefers-reduced-motion: reduce" in raw
    for utility in (".motion-safe-pointer", ".motion-reduce-hide", ".motion-optional", "animation: none !important"):
        assert utility in raw
    assert "@import" not in raw
    assert "url(" not in raw


def _assert_no_external_resources(path: Path) -> None:
    raw = path.read_text(encoding="utf-8")
    assert "@import" not in raw
    assert "url(http" not in raw
    assert "url('http" not in raw
    assert 'url("http' not in raw
    if path.suffix == ".html":
        assert not re.search(r"<script[^>]+src=[\"']https?://", raw, flags=re.IGNORECASE)
        assert not re.search(r"<link[^>]+href=[\"']https?://", raw, flags=re.IGNORECASE)
        assert not re.search(r"<img[^>]+src=[\"']https?://", raw, flags=re.IGNORECASE)
        assert not re.search(r"<iframe[^>]+src=[\"']https?://", raw, flags=re.IGNORECASE)
        # Only the explicit GitHub link and local loopback example hints may appear.
        external = set(re.findall(r"https?://[^\s\"'<>)]+", raw))
        remote = {
            item for item in external
            if not re.match(r"^https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?(?:/|$)", item)
        }
        assert remote <= {"https://github.com/jerrystark7/TapJury"}


def test_pages_and_stylesheets_have_no_external_resources() -> None:
    pages = [SITE / "index.html", SITE / "docs.html", REPORT / "report.html"]
    for page in pages:
        raw = page.read_text(encoding="utf-8")
        assert '<html lang="zh-CN">' in raw
        assert 'name="viewport"' in raw
        assert 'rel="icon" href="/assets/brand/favicon.svg"' in raw
        assert 'href="/assets/tokens.css"' in raw
        _assert_no_external_resources(page)
    for css in (SITE / "site.css", REPORT / "report.css"):
        raw = css.read_text(encoding="utf-8")
        assert "@import" not in raw
        assert "http://" not in raw and "https://" not in raw
        assert "url(" not in raw
    assert "https://github.com/jerrystark7/TapJury" in (SITE / "index.html").read_text(encoding="utf-8")


def test_website_required_copy_selectors_and_api_paths() -> None:
    html = (SITE / "index.html").read_text(encoding="utf-8")
    js = (SITE / "site.js").read_text(encoding="utf-8")
    assert "看 AI 用户亲手试用你的产品。" in html
    for text in (
        "测试网址",
        "开始测试",
        "看一次真实回放",
        "真实案例",
        "平台支持",
        "接入 Agent",
        "隐私与运行位置",
        "文档与项目",
        "Codex",
        "Claude Code",
        "DeepSeek Harness",
        "尚未逐一实测/未验收",
        "回放",
        "github.com/jerrystark7/TapJury",
        "/site/docs.html",
    ):
        assert text in html, f"missing website copy: {text}"
    for dynamic_copy in ("桌面 App", "Android 真机", "iOS 真机"):
        assert dynamic_copy in html or dynamic_copy in js, f"missing capability copy: {dynamic_copy}"
    for element_id in (
        "url-form",
        "url-input",
        "start-button",
        "user-count",
        "include-input",
        "exclude-input",
        "mode-url",
        "mode-app",
        "app-panel",
        "connection-status",
        "connection-panel",
        "retry-health-button",
        "replay-button",
        "replay-label",
        "plan-preview",
        "plan-cases",
        "plan-users",
        "plan-explore",
        "add-case-form",
        "add-case-button",
        "confirm-run-button",
        "real-case",
        "real-case-content",
        "platform-support",
        "capabilities-list",
        "check-environment-button",
        "hosts",
        "host-tab-codex",
        "host-tab-claude-code",
        "host-tab-deepseek-harness",
        "host-panel-codex",
        "host-panel-claude-code",
        "host-panel-deepseek-harness",
        "privacy",
        "docs",
        "mobile-menu-button",
        "site-nav",
    ):
        assert f'id="{element_id}"' in html, f"missing website id {element_id}"
    for interactive_id in (
        "url-form",
        "url-input",
        "start-button",
        "user-count",
        "connection-status",
        "connection-panel",
        "retry-health-button",
        "replay-button",
        "replay-label",
        "replay-status",
        "analyze-error",
        "analyze-status",
        "plan-preview",
        "plan-summary",
        "plan-cases",
        "plan-users",
        "plan-explore",
        "plan-target",
        "plan-status",
        "plan-error",
        "confirm-run-button",
        "plan-reset-button",
        "real-case-content",
        "real-case-badge",
        "capabilities-list",
        "app-capabilities",
        "check-environment-button",
        "mobile-menu-button",
        "site-nav",
    ):
        assert f"#{interactive_id}" in js or f'"{interactive_id}"' in js, (
            f"website JS does not reference interactive element {interactive_id}"
        )
    for api_path in (
        "/api/health",
        "/api/analyze",
        "/api/runs",
        "/api/apps/capabilities",
        "/api/runs/",
        "/handle",
        "/retest",
        "/retests",
        "/live/",
        "/report/",
    ):
        if api_path in ("/handle", "/retest", "/retests"):
            continue  # report page owns these
        assert api_path in js, f"site.js missing API path {api_path}"
    for behaviour in (
        "fetchJSON",
        "source === \"replay\"",
        "?replay=1",
        "user_count",
        "include",
        "exclude",
        "重试",
        "模型不可用",
        "目标未获授权",
        "window.location.assign",
        "plan:",
    ):
        assert behaviour in js, f"site.js missing behaviour hook {behaviour}"


def test_report_page_required_copy_selectors_and_api_paths() -> None:
    html = (REPORT / "report.html").read_text(encoding="utf-8")
    js = (REPORT / "report.js").read_text(encoding="utf-8")
    css = (REPORT / "report.css").read_text(encoding="utf-8")
    for text in (
        "TapJury 首页",
        "看本轮回放",
        "下载",
        "优化清单",
        "体验观察",
        "需要补测",
        "探索与待确认",
        "全部任务与轨迹",
        "复测对比",
        "复测历史",
        "证据索引",
        "范围、环境与停止记录",
        "保存时与重开后",
        "证据不可用",
        "步骤快照",
        "复测这一项",
        "已处理",
        "补测建议",
        "原报告证据",
        "本轮证据",
        "未复测任务",
    ):
        if text in ("证据不可用", "步骤快照", "复测这一项", "已处理", "补测建议", "原报告证据", "本轮证据", "未复测任务"):
            assert text in js, f"missing report behaviour copy: {text}"
        else:
            assert text in html or text in js, f"missing report copy: {text}"
    for element_id in (
        "report-hero",
        "report-conclusion",
        "report-narrative",
        "report-badges",
        "top-key-evidence-link",
        "coverage",
        "coverage-summary",
        "segmented-bar",
        "result-filters",
        "counts-row",
        "platform-note",
        "coverage-details",
        "issues-section",
        "issue-filters",
        "issue-status-filter",
        "issue-list",
        "key-frames",
        "key-frames-list",
        "ux-section",
        "ux-list",
        "needs-retest",
        "needs-retest-body",
        "explore-section",
        "explore-body",
        "tasks-section",
        "case-list",
        "comparison-section",
        "comparison-body",
        "retests-section",
        "retests-body",
        "evidence-section",
        "evidence-list",
        "evidence-gap",
        "details-section",
        "details-body",
        "retest-dialog",
        "retest-form",
        "retest-case",
        "retest-version",
        "retest-entry",
        "retest-submit",
        "retest-cancel",
        "retest-error",
        "download-md",
        "download-json",
        "live-link",
        "loading-state",
        "error-state",
        "report-content",
    ):
        assert f'id="{element_id}"' in html, f"missing report id {element_id}"
    for api_path in (
        "/api/runs/",
        "/report",
        "/retests",
        "/handle",
        "/retest",
        "/runs/",
        "/live/",
        "sessions/",
        "report.md",
        "report.json",
    ):
        assert api_path in js, f"report.js missing API path {api_path}"
    for behaviour in (
        "evidence_before",
        "evidence_after",
        "save_feedback",
        "reopen_view",
        "target_version",
        "case_id",
        "/handle",
        "handled",
        "retest-case",
        "window.location.assign",
        "resultFilter",
        "priorityFilter",
        "statusFilter",
        "step-",
    ):
        if behaviour == "step-":
            continue
        assert behaviour in js, f"report.js missing behaviour {behaviour}"
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in css
    assert "grid-template-columns: 1fr" in css
    assert "@media (max-width: 767px)" in css


def test_local_static_references_and_anchors_resolve() -> None:
    index = (SITE / "index.html").read_text(encoding="utf-8")
    docs = (SITE / "docs.html").read_text(encoding="utf-8")
    report = (REPORT / "report.html").read_text(encoding="utf-8")

    def ids_in(html: str) -> set[str]:
        return set(re.findall(r'id="([^"]+)"', html))

    index_ids = ids_in(index)
    for anchor in re.findall(r'href="#([^"]+)"', index):
        assert anchor in index_ids, f"index anchor #{anchor} has no target"
    docs_ids = ids_in(docs)
    for anchor in re.findall(r'/site/docs\.html#([^"]+)', index):
        assert anchor in docs_ids, f"docs anchor #{anchor} missing"
    for anchor in re.findall(r'href="#([^"]+)"', docs):
        assert anchor in docs_ids, f"docs anchor #{anchor} has no target"
    report_ids = ids_in(report)
    for anchor in re.findall(r'href="#([^"]+)"', report):
        if anchor in ("live-link",):
            continue
        assert anchor in report_ids, f"report anchor #{anchor} has no target"

    # Referenced local files exist under web/.
    for pattern, html in ((r'(?:href|src)="(/site/[^"#]+|/assets/[^"#]+|/report/[^"#]+)"', index),):
        for target in re.findall(pattern, html):
            if target.startswith("/report/"):
                continue
            relative = target.lstrip("/")
            assert (WEB_DIR / relative).is_file(), f"missing static target {target}"
    for html in (docs, report):
        for target in re.findall(r'(?:href|src)="(/site/[^"#]+|/assets/[^"#]+|/report/report\.(?:css|js))"', html):
            relative = target.lstrip("/")
            assert (WEB_DIR / relative).is_file(), f"missing static target {target}"
    for target in re.findall(r'"/(assets/[^"]+)"', (SITE / "site.js").read_text(encoding="utf-8")):
        assert (WEB_DIR / target.lstrip("/")).is_file(), f"site.js references missing {target}"
    # Pages reference their own css/js through the contract static routes.
    assert 'href="/site/site.css"' in index and 'src="/site/site.js"' in index
    assert 'href="/site/site.css"' in docs
    assert 'href="/report/report.css"' in report and 'src="/report/report.js"' in report
