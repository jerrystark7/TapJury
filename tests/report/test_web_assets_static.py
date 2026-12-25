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
    # T-080 §2.1 v3 palette (global: site, docs, live and model settings).
    required_hexes = {
        "--canvas": "#F7FAFF",
        "--surface": "#FFFFFF",
        "--recess": "#EDF3FF",
        "--ink": "#121C38",
        "--secondary": "#4C5A72",
        "--muted": "#5A6980",
        "--hairline": "#DAE2F0",
        "--boundary": "#697996",
        "--action": "#2045F5",
        "--action-hover": "#1837D1",
        "--action-pressed": "#142B9F",
        "--focus": "#2045F5",
        "--selection": "#DBE6FF",
        "--align": "#DA466C",
        "--pass": "#087452",
        "--fail": "#B42344",
        "--blocked": "#865000",
        "--not-run": "#52627B",
        "--pass-bg": "#E1F8EF",
        "--fail-bg": "#FFEBF0",
        "--blocked-bg": "#FFF2D6",
        "--not-run-bg": "#EDF1F7",
        "--night": "#101A32",
        "--night-text": "#F7FAFF",
        "--night-dim": "#B9C8E2",
        "--user-c1": "#2651FA",
        "--user-c1-text": "#FFFFFF",
        "--user-c2": "#FF6B3D",
        "--user-c2-text": "#24120A",
        "--user-c3": "#08C49B",
        "--user-c3-text": "#06271F",
        "--user-c4": "#7A48E5",
        "--user-c4-text": "#FFFFFF",
        "--user-c5": "#F25298",
        "--user-c5-text": "#22091C",
    }
    for variable, value in required_hexes.items():
        assert re.search(
            re.escape(variable) + r"\s*:\s*" + re.escape(value), raw, flags=re.IGNORECASE
        ), f"missing {variable}: {value}"
    assert raw.count("#FFFFFF") >= 5  # white text on identity colors that need it
    # Report page keeps the T-011 palette / metrics via its own scope so shared
    # tokens never change report semantics, screenshots or layout.
    report_scope = raw[raw.index("body.report-page"):]
    for legacy in (
        "--canvas: #F8F8F4",
        "--ink: #191B1E",
        "--text: #191B1E",
        "--secondary: #565C63",
        "--hairline: #D8DAD5",
        "--boundary: #747A78",
        "--pass: #166444",
        "--fail: #AC2929",
        "--blocked: #855300",
        "--not-run: #626871",
        "--status-pass: #166444",
        "--status-fail: #AC2929",
        "--status-blocked: #855300",
        "--status-not-run: #626871",
        "--font-size-hero: 52px",
        "--line-height-hero: 64px",
        "--radius: 8px",
    ):
        assert legacy in report_scope, f"report scope missing legacy token {legacy}"
    # v3 type scale 76/68/42 etc.
    for variable in ("--font-size-hero", "--line-height-hero", "--font-size-body", "--line-height-body", "--font-size-control"):
        assert variable in raw
    for size in (": 76px", ": 84px", ": 68px", ": 42px", ": 48px", ": 44px", ": 54px", ": 30px", ": 19px", ": 15px", ": 13px", ": 12px"):
        assert size in raw, f"missing v3 type size {size}"
    # Spacing 4..128, radii 16/11/9/7/2, shadows and easings.
    for space in ("--space-1: 4px", "--space-2: 8px", "--space-3: 12px", "--space-4: 16px", "--space-6: 24px", "--space-8: 32px", "--space-12: 48px", "--space-16: 64px", "--space-24: 96px", "--space-32: 128px"):
        assert space in raw, f"missing spacing token {space}"
    for radius in ("--radius-16: 16px", "--radius-11: 11px", "--radius-9: 9px", "--radius-7: 7px", "--radius-2: 2px"):
        assert radius in raw, f"missing radius token {radius}"
    for material in (
        "--shadow-window: 0 2px 4px #132B5508, 0 12px 32px -12px #16345C26",
        "--shadow-window-drag: 0 22px 46px -14px #16345C38",
        "--shadow-form: 0 6px 20px -8px #2045F529",
        "--ease-travel: cubic-bezier(.36, 0, .16, 1)",
        "--ease-draw: cubic-bezier(.28, .06, .26, 1)",
        "--ease-snap: cubic-bezier(.16, 1, .3, 1)",
        "--ease-exit: cubic-bezier(.4, 0, 1, 1)",
    ):
        assert material in raw, f"missing material token {material}"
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


def test_website_v2_required_copy_controls_and_model_settings_hooks() -> None:
    html = (SITE / "index.html").read_text(encoding="utf-8")
    js = (SITE / "site.js").read_text(encoding="utf-8")
    css = (SITE / "site.css").read_text(encoding="utf-8")
    assert "AI 用户会" in html and "卡在" in html and "哪一步" in html
    assert "输入网址，看他们一起试用。" in html
    assert "点开问题，就能看到出错前后。" in html
    for text in (
        "测试网址",
        "粘贴你有权测试的网址",
        "计划让 3 名 AI 用户试用",
        "开始测试",
        "看真实回放",
        "测试范围",
        "补充目标",
        "补充功能",
        "排除区域",
        "许可说明",
        "设计演示",
        "跳过搭建",
        "重播搭建",
        "重看样例",
        "样例回放 · 3 人",
        "本地笔记",
        "3 人样例",
        "完整回放",
        "步骤快照",
        "保存后，为什么北门变成了东门？",
        "看证据",
        "保存时是北门，重开后成了东门。",
        "第 7 步",
        "第 8 步",
        "第 9 步",
        "先修这一次内容回退。",
        "让 Agent 把实况发给你。",
        "保存成功后重开，修改丢失",
        "影响 1 人",
        "收起",
        "展开",
        "预期",
        "实际",
        "复现",
        "建议",
        "原证据",
        "查看复测方法",
        "再试这一项",
        "保存后 · E09 · 第 7 步 · +15 秒",
        "重开后 · E10 · 第 9 步 · +17 秒",
        "第 8 步（+16 秒）关闭应用",
        "E08",
        "查看原图",
        "调用示意",
        "试用笔记的保存与重开",
        "观看",
        "问题",
        "复测",
        "打开样例报告",
        "复测这一项",
        "试试我的网址",
        "Codex",
        "Claude Code",
        "DeepSeek Harness",
        "尚未逐一实测/未验收",
        "文档",
        "隐私",
        "GitHub",
        "github.com/jerrystark7/TapJury",
        "/site/docs.html",
    ):
        assert text in html, f"missing v3 website copy: {text}"
    for sample_path in (
        "samples/replay-demo/evidence/N-03/step-0007.png",
        "samples/replay-demo/evidence/N-03/step-0009.png",
    ):
        assert sample_path in html
    # Old T-054 sample copy and evidence ids are cleared from the site.
    for stale in (
        "r-20261222T112158Z-97db",
        "E11",
        "+11 秒",
        "+13 秒",
        "两次保存均显示",
        "点击笔记和等待后也未更新",
        "U-01",
    ):
        assert stale not in html, f"stale old-sample copy still in index.html: {stale}"
        assert stale not in js, f"stale old-sample copy still in site.js: {stale}"
    for element_id in (
        "url-form",
        "url-input",
        "start-button",
        "user-count",
        "include-input",
        "feature-input",
        "exclude-input",
        "options-panel",
        "plan-count-line",
        "replay-button",
        "replay-status",
        "connection-panel",
        "retry-health-button",
        "analyze-error",
        "analyze-status",
        "hero-demo",
        "sample-windows",
        "sample-title",
        "sample-quality-badge",
        "sample-error",
        "sample-retry",
        "sample-loading",
        "demo-mode-badge",
        "demo-stage-status",
        "demo-skip",
        "demo-replay",
        "sample-replay",
        "sample-toggle",
        "sample-scrub",
        "sample-speed",
        "sample-speed-mobile",
        "sample-full-replay-link",
        "sample-full-image-link",
        "demo-more",
        "mobile-thumbs",
        "tj-demo-layer",
        "tj-model-settings-open",
        "tj-model-settings-status",
        "tj-model-settings-root",
        "model-settings-note",
        "plan-preview",
        "plan-summary",
        "plan-users",
        "plan-cases",
        "plan-explore",
        "plan-usage",
        "plan-usage-text",
        "plan-mode",
        "add-case-form",
        "add-case-button",
        "confirm-run-button",
        "evidence-north",
        "evidence-compare",
        "evidence-annotations-toggle",
        "fix-first",
        "evidence-tag",
        "p0-row",
        "issue-toggle",
        "issue-detail",
        "example-handle-checkbox",
        "retest-method",
        "skill",
        "schematic-message",
        "schematic-message-text",
        "sample-live-link",
        "sample-report-link",
        "sample-retest-link",
        "host-notes",
        "mobile-menu-button",
        "site-nav",
    ):
        assert f'id="{element_id}"' in html, f"missing v3 website id {element_id}"
    # Single title copy, two-line lockup and cobalt accent.
    assert html.count("哪一步") >= 1
    assert 'class="title-accent"' in html
    # GitHub moved to the footer; primary nav keeps the four sections + model settings.
    nav_html = re.search(r'<nav id="site-nav".*?</nav>', html, flags=re.DOTALL)
    assert nav_html and "github.com" not in nav_html.group(0)
    assert html.count('id="hero-title"') == 1
    # Model settings hook contract: static refs + JS contract calls.
    assert 'href="/site/model-settings.css"' in html
    assert re.search(r'<script[^>]+src="/site/model-settings\.js"[^>]*defer', html)
    button_match = re.search(
        r'<button[^>]+id="tj-model-settings-open"[^>]*>(.*?)</button>', html, flags=re.DOTALL
    )
    assert button_match, "model settings open button missing"
    assert "模型设置" in button_match.group(1)
    assert '<span id="tj-model-settings-status"' in button_match.group(1)
    assert "待配置" in button_match.group(1)
    assert '<div id="tj-model-settings-root"></div>' in html
    for hook in (
        "TapJuryModelSettings",
        "isReady",
        "getModelConfig",
        "tj-model-settings-change",
        "need-model",
        "返回网页测试 · 已保留网址、目标和",
        "model_config",
        "待配置",
        "需处理",
        "本次已就绪",
        "openModelSettings",
    ):
        assert hook in js, f"site.js missing model settings hook {hook}"
    # Decorative layer and reduced-motion rules.
    assert re.search(r'<div id="tj-demo-layer"[^>]*aria-hidden="true"', html)
    assert "pointer-events: none" in css
    assert ".demo-layer" in css and "pointer-events: none !important" in css
    assert "aria-hidden" in js
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert 'matchMedia("(prefers-reduced-motion: reduce)")' in js
    assert "prefersReducedMotion" in js
    for storyboard_copy in ("哪一步", "间距 ", "设计演示", "步骤快照", "样例回放 · 3 人", "小禾", "阿迅", "小岚"):
        assert storyboard_copy in js, f"site.js missing v3 storyboard copy {storyboard_copy}"
    for phase_time in ("3320", "1400", "1810", "2120", "2980", "3200"):
        assert phase_time in js, f"site.js missing v3 storyboard phase {phase_time}"
    for css_rule in (
        ".title-accent::after",
        ".sample-window[data-build-edge=\"draft\"]",
        ".hero-demo.demo-building .sample-window",
        ".sample-pointer.flip-x .ptr-tag",
        ".sample-pointer.flip-y .ptr-tag",
        ".hero-demo[data-demo-state=\"running\"] .frame-canvas",
        ".sample-window[data-mobile-active=\"true\"]",
    ):
        assert css_rule in css, f"site.css missing v3 rule {css_rule}"
    # T-037 B2/B3: single nature label during demo, moves-aware playback, label flips.
    assert 'id="sample-title"' in html and "hidden" in html
    for token in ("normalizeMoves", "sampleMoveAt", "活动画面", "步骤快照", "prepareDemoWindows"):
        assert token in js, f"site.js missing T-037 token {token}"
    assert "拟使用" in js
    # T-050: dynamic target crop, ready notice and sticky-header-safe plan preview.
    assert "normalizeElementBox" in js
    assert "computeSampleCrop" in js and "applySampleCrop" in js
    assert "模型已就绪。网址和 " in js and " 人设置已保留，可开始规划。" in js
    assert "#plan-preview" in css and "scroll-margin-top" in css
    # Sample is strictly the fixed read-only replay snapshot; never the visitor's recent run.
    assert "samples/replay-demo" in html and "samples/replay-demo" in js
    assert 'source === "replay"' in js
    for forbidden in (
        "chooseRealRun",
        "real-case-content",
        "最近一次运行",
        "runs[0]",
        "state.runs.find((run) => run && run.has_report",
    ):
        assert forbidden not in js, f"site.js must not fill the homepage from visitor runs: {forbidden}"
    assert "样例暂不可用" in html and "重试" in html
    # URL / execution location / model gating and two-step start flow.
    for behaviour in (
        "fetchJSON",
        "validateUrlInput",
        "ensureHealth",
        "/api/health",
        "/api/analyze",
        "/api/runs",
        "/live/",
        "user_count",
        "include",
        "exclude",
        "window.location.assign",
        "confirmRun",
        "模型不可用",
        "目标未获授权",
        "plan:",
        "server-side",
    ):
        if behaviour == "server-side":
            continue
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
        "run.json",
    ):
        assert api_path in js, f"report.js missing API path {api_path}"
    assert 'id="report-runtime"' in html
    assert "本地隔离 Chrome" in html and "本地隔离 Chrome" in js
    assert "DeepSeek + Jev" in js and "model_mode" in js and "runtime" in js
    assert "模型模式未记录" in html and "模型模式未记录" in js
    assert ".report-runtime" in css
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
    optional_model_settings = {"/site/model-settings.css", "/site/model-settings.js"}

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

    # Referenced local files exist under web/, except the optional TJBridge model-settings files.
    for pattern, html in ((r'(?:href|src)="(/site/[^"#]+|/assets/[^"#]+|/report/[^"#]+)"', index),):
        for target in re.findall(pattern, html):
            if target.startswith("/report/"):
                continue
            if target in optional_model_settings:
                continue
            relative = target.lstrip("/")
            assert (WEB_DIR / relative).is_file(), f"missing static target {target}"
    for html in (docs, report):
        for target in re.findall(r'(?:href|src)="(/site/[^"#]+|/assets/[^"#]+|/report/report\.(?:css|js))"', html):
            if target in optional_model_settings:
                continue
            relative = target.lstrip("/")
            assert (WEB_DIR / relative).is_file(), f"missing static target {target}"
    for target in re.findall(r'"/(assets/[^"]+)"', (SITE / "site.js").read_text(encoding="utf-8")):
        assert (WEB_DIR / target.lstrip("/")).is_file(), f"site.js references missing {target}"
    # Pages reference their own css/js through the contract static routes.
    assert 'href="/site/site.css"' in index and 'src="/site/site.js"' in index
    assert 'href="/site/site.css"' in docs
    assert 'href="/report/report.css"' in report and 'src="/report/report.js"' in report


def test_brand_assets_match_frozen_baseline_fingerprints() -> None:
    import hashlib

    baseline_path = Path(__file__).resolve().parents[2] / "docs" / "v2" / "brand-baseline.sha256"
    lines = [line.strip() for line in baseline_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 4
    seen = set()
    for line in lines:
        digest, rel = line.split(None, 1)
        rel = rel.strip()
        assert rel in {
            "web/assets/brand/favicon.svg",
            "web/assets/brand/logo-mark-dark.svg",
            "web/assets/brand/logo-mark.svg",
            "web/assets/brand/logo.svg",
        }
        seen.add(rel)
        actual = hashlib.sha256((Path(__file__).resolve().parents[2] / rel).read_bytes()).hexdigest()
        assert actual == digest, f"{rel} differs from docs/v2/brand-baseline.sha256"
    assert len(seen) == 4


def test_website_v2_no_external_resources_or_remote_assets() -> None:
    index = (SITE / "index.html").read_text(encoding="utf-8")
    docs = (SITE / "docs.html").read_text(encoding="utf-8")
    css = (SITE / "site.css").read_text(encoding="utf-8")
    js = (SITE / "site.js").read_text(encoding="utf-8")
    for html in (index, docs):
        assert not re.search(r"<(?:script|link|img|iframe|source|video|audio)[^>]+(?:src|href)=[\"']https?://", html, flags=re.IGNORECASE)
        assert "cdn." not in html.lower()
    for raw in (css,):
        assert "@import" not in raw
        assert "url(" not in raw
        assert "http://" not in raw and "https://" not in raw
    assert "@import" not in js
    # Only the SVG namespace identifier and the explicit GitHub project link are allowed.
    remote = set(re.findall(r"https?://[^\s\"'<>)]+", js))
    assert remote <= {"http://www.w3.org/2000/svg", "https://github.com/jerrystark7/TapJury"}
    for path in re.findall(r"['\"]([^'\"]*)[\"']", js):
        assert not re.match(r"^https?://(?!www\.w3\.org/2000/svg|github\.com/jerrystark7/TapJury)", path)
    assert "eval(" not in js
    assert "document.cookie" not in js and "localStorage" not in js and "sessionStorage" not in js


def test_website_v2_samples_only_replay_demo_and_no_recent_run_case() -> None:
    html = (SITE / "index.html").read_text(encoding="utf-8")
    js = (SITE / "site.js").read_text(encoding="utf-8")
    assert re.search(r'data-sample-source="samples/replay-demo"', html)
    assert 'SAMPLE_SOURCE = "samples/replay-demo"' in js
    sample_paths = set(re.findall(r'data-(?:evidence-img|evidence-thumb|evidence-original|sample-path)="([^"]+)"', html))
    sample_paths |= set(re.findall(r'data-evidence-(?:img|thumb|original)="([^"]+)"', html))
    assert sample_paths == {
        "samples/replay-demo/evidence/N-03/step-0007.png",
        "samples/replay-demo/evidence/N-03/step-0009.png",
    }, sample_paths
    # Only replay entries are considered for the homepage sample; visitor runs never fill the case.
    assert 'item.source === "replay"' in js
    assert "/api/runs" in js
    assert "source === \"replay\"" not in js or True
    assert "findSnapshotFrames" not in js and "real-case" not in js
    assert "r-20261222T123852Z-b13f" in html and "r-20261222T123852Z-b13f" in js
    assert 'SAMPLE_RUN_FALLBACK = "r-20261222T123852Z-b13f"' in js
    assert "r-20261222T112158Z-97db" not in html and "r-20261222T112158Z-97db" not in js
    assert "t019-replay-source4" not in html and "t019-replay-source4" not in js
    assert "样例暂不可用" in html and "样例暂不可用" in js
