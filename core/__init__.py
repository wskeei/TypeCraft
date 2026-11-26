"""Core engine for Markdown-to-DOCX formatting and byte-preserving figure insertion."""

VERSION = "1.1.0"

from .config import (  # noqa: F401
    DEFAULT_MARKDOWN_CONFIG,
    FigureSettings,
    PAPER_SIZES_CM,
    ToolError,
    load_figure_settings,
    load_markdown_config,
    normalize_markdown_config,
)
from .docx_builder import build_docx_bytes, build_docx_file  # noqa: F401
from .figure_inserter import format_report, insert, make_plan, next_output  # noqa: F401
from .inspector import (  # noqa: F401
    build_figure_manifest,
    format_inspect_report,
    format_manifest_report,
    inspect_markdown,
)
from .markdown_parser import (  # noqa: F401
    FIGURE_MARKER_PATTERN,
    clean_inline_markdown,
    parse_markdown,
    parse_markdown_documents,
    split_markdown_row,
    visual_length,
)
from .presets import (  # noqa: F401
    BUILTIN_PRESETS,
    delete_preset,
    find_project_config,
    list_presets,
    load_preset,
    presets_dir,
    resolve_figure_settings,
    resolve_markdown_config,
    save_preset,
)
from .renderer import (  # noqa: F401
    SUPPORTED_SOURCE_EXTENSIONS,
    discover_diagram_sources,
    find_drawio_binary,
    find_rsvg_binary,
    format_render_report,
    render_diagram,
    render_diagrams,
)
