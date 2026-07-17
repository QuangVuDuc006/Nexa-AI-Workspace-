import json
import shutil
import subprocess
from pathlib import Path

import pytest


PROJECT_DIR = Path(__file__).resolve().parents[1]


def run_citation_module(script, tmp_path):
    node = shutil.which("node")

    if not node:
        pytest.skip("node is not available")

    source = PROJECT_DIR / "static" / "js" / "render" / "citations.js"
    module_path = tmp_path / "citations.mjs"
    module_path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    runner = tmp_path / "runner.mjs"
    runner.write_text(script.replace("__MODULE__", module_path.as_uri()), encoding="utf-8")
    result = subprocess.run(
        [node, str(runner)],
        check=True,
        text=True,
        capture_output=True,
    )
    return json.loads(result.stdout)


def test_frontend_citation_renderer_converts_known_marker_to_reference_parts(tmp_path):
    result = run_citation_module(
        """
        import { citationMarkerParts, citationDisplayText, citationTitle } from "__MODULE__";
        const citations = [{
          id: "1",
          citation_id: "1",
          filename: "3-HistogramProcessing.pdf",
          page_number: 3,
          chunk_index: 0,
          section_title: "Histogram Equalization",
          url: "/api/documents/doc-1/content#page=3"
        }];
        const parts = citationMarkerParts("Contrast improves [[cite:1]].", citations);
        console.log(JSON.stringify({
          parts,
          label: citationDisplayText(citations[0]),
          title: citationTitle(citations[0])
        }));
        """,
        tmp_path,
    )

    assert result["parts"][1]["type"] == "citation"
    assert result["parts"][1]["citationId"] == "1"
    assert result["parts"][1]["citation"]["url"] == "/api/documents/doc-1/content#page=3"
    assert result["label"] == "3-HistogramProcessing p.3"
    assert result["title"] == '3-HistogramProcessing.pdf - page 3 - section "Histogram Equalization" - chunk 1'


def test_frontend_citation_renderer_creates_visible_accessible_reference(tmp_path):
    result = run_citation_module(
        """
        import { createCitationReference } from "__MODULE__";
        const reference = createCitationReference({
            id: "2",
            filename: "7-FrequencyFiltering.pdf",
            page_number: 14,
            chunk_index: 1
        }, "2", {
            createElement(tag) {
                return {
                    tagName: tag,
                    className: "",
            title: "",
            textContent: "",
            href: "",
            target: "",
            rel: "",
            dataset: {},
                    attributes: {},
                    setAttribute(name, value) {
                        this.attributes[name] = value;
                    }
                };
            }
        });
        console.log(JSON.stringify({
          tagName: reference.tagName,
          className: reference.className,
          textContent: reference.textContent,
          title: reference.title,
          ariaLabel: reference.attributes["aria-label"],
          href: reference.href,
          target: reference.target,
          rel: reference.rel
        }));
        """,
        tmp_path,
    )

    assert result["tagName"] == "span"
    assert result["className"] == "citation-ref"
    assert result["textContent"] == "[2 | 7-FrequencyFiltering p.14]"
    assert result["title"] == "7-FrequencyFiltering.pdf - page 14 - chunk 2"
    assert result["ariaLabel"] == "Source 2: 7-FrequencyFiltering.pdf - page 14 - chunk 2"
    assert result["href"] == ""


def test_frontend_citation_renderer_opens_pdf_sources_in_preview_and_includes_excerpt(tmp_path):
    result = run_citation_module(
        """
        import { createCitationReference } from "__MODULE__";
        const reference = createCitationReference({
            id: "3", filename: "guide.pdf", page_number: 4, chunk_index: 0,
            sourceExcerpt: "Install the application before configuring it.",
            url: "/api/documents/doc-3/content#page=4",
            previewUrl: "/api/documents/doc-3/preview#page=4"
        }, "3", {
            createElement(tag) {
                return { tagName: tag, className: "", title: "", textContent: "", href: "", target: "", rel: "", dataset: {}, attributes: {}, setAttribute(name, value) { this.attributes[name] = value; } };
            }
        });
        console.log(JSON.stringify(reference));
        """,
        tmp_path,
    )

    assert result["tagName"] == "button"
    assert result["type"] == "button"
    assert result["dataset"]["action"] == "open-document-preview"
    assert result["dataset"]["previewUrl"] == "/api/documents/doc-3/preview#page=4"
    assert result["dataset"]["downloadUrl"] == "/api/documents/doc-3/content#page=4"
    assert result["attributes"]["aria-haspopup"] == "dialog"
    assert "Excerpt: Install the application before configuring it." in result["title"]


def test_frontend_citation_renderer_keeps_non_pdf_source_as_download_link(tmp_path):
    result = run_citation_module(
        """
        import { createCitationReference } from "__MODULE__";
        const reference = createCitationReference({
            id: "4", filename: "guide.txt", chunk_index: 0,
            url: "/api/documents/doc-4/content"
        }, "4", {
            createElement(tag) {
                return { tagName: tag, className: "", title: "", textContent: "", href: "", target: "", rel: "", dataset: {}, attributes: {}, setAttribute(name, value) { this.attributes[name] = value; } };
            }
        });
        console.log(JSON.stringify(reference));
        """,
        tmp_path,
    )

    assert result["tagName"] == "a"
    assert result["href"] == "/api/documents/doc-4/content"
    assert result["target"] == "_blank"
    assert result["rel"] == "noopener noreferrer"


def test_frontend_citation_renderer_keeps_source_and_unknown_markers_as_text(tmp_path):
    result = run_citation_module(
        """
        import { citationMarkerParts } from "__MODULE__";
        console.log(JSON.stringify(citationMarkerParts("Known [[source:1]], unknown [[cite:9]].", [{ id: "1", filename: "a.pdf" }])));
        """,
        tmp_path,
    )

    assert all(part["type"] == "text" for part in result)
    assert "".join(part["text"] for part in result) == "Known [[source:1]], unknown [[cite:9]]."


def test_frontend_citation_renderer_keeps_bare_brackets_as_text(tmp_path):
    result = run_citation_module(
        """
        import { citationMarkerParts } from "__MODULE__";
        console.log(JSON.stringify(citationMarkerParts("Known [1], unknown [9].", [{ id: "1", filename: "a.pdf" }])));
        """,
        tmp_path,
    )

    assert result == [{"type": "text", "text": "Known [1], unknown [9]."}]


def test_frontend_citation_renderer_is_wired_after_markdown_and_skips_math_code():
    chat_js = (PROJECT_DIR / "static" / "chat.js").read_text(encoding="utf-8")
    citations_js = (PROJECT_DIR / "static" / "js" / "render" / "citations.js").read_text(encoding="utf-8")
    streaming_js = (PROJECT_DIR / "static" / "js" / "render" / "streaming.js").read_text(encoding="utf-8")

    assert "renderSanitizedMarkdown(fragment, text)" in chat_js
    assert "replaceCitationMarkers(fragment, options.citations || [])" in chat_js
    assert "code, pre, kbd, samp, .katex, .math-inline, .math-block" in citations_js
    assert 'from "./citations.js"' in streaming_js
    assert "replaceCitationMarkers(state.content, state.citations || [])" in streaming_js
    assert "state.citations = message.citations || []" in streaming_js
    assert "renderKatexMathInElement(content)" in streaming_js
    assert "citations: message.citations || []" in streaming_js
    assert "createCitationReference" in citations_js
    assert "citation-ref" in citations_js
    assert "open-document-preview" in citations_js
    assert "openDocumentPreview" in chat_js
    assert "documentPreviewDialog" in chat_js
    assert 'method: "HEAD"' in chat_js
    assert 'response.headers.get("X-Document-Preview-Error-Code")' in chat_js
    assert 'response.headers.get("X-Document-Preview-Error-Message")' in chat_js
    assert "setDocumentPreviewStatus(message, errorCode)" in chat_js
    assert 'typeof event.reply === "string"' in chat_js
    template = (PROJECT_DIR / "templates" / "index.html").read_text(encoding="utf-8")
    assert "document-preview-frame" in template
    assert "document-preview-status" in template
    iframe = template.split('<iframe class="document-preview-frame"', 1)[1].split("></iframe>", 1)[0]
    assert "sandbox=" not in iframe


def test_pending_attachment_client_id_is_not_overwritten_by_empty_server_id():
    chat_js = (PROJECT_DIR / "static" / "chat.js").read_text(encoding="utf-8")

    attachment_push = chat_js.split("pendingAttachments.push({", 1)[1].split("});", 1)[0]
    assert attachment_push.index("...attachment") < attachment_push.index("id: attachment.id || createId")
    assert "if (!attachmentId) {\n            return;\n        }" in chat_js
